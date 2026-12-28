/*
    Who may read what was copied, and for how long.

    On Wayland every paste goes through KWin: an app that wants the text calls "receive"
    on an offer, and KWin passes that on to the app that copied it, through the virtual
    function AbstractDataSource::requestData. This plugin stands at that one spot.

    - The user just pressed paste, or the app reads its own copy: passed on at once.
    - Anything else waits until the user has answered bi-privacy's question. No answer,
      or no bi-privacy: the app gets nothing.
    - Two minutes after the last copy, everything is forgotten.

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "abstract_data_source.h"

#include <input.h>
#include <input_event.h>
#include <input_event_spy.h>
#include <main.h>
#include <plugin.h>
#include <utils/filedescriptor.h>
#include <wayland/display.h>
#include <wayland/seat.h>
#include <wayland_server.h>
#include <window.h>
#include <workspace.h>

#include <KConfigGroup>
#include <KConfigWatcher>
#include <KSharedConfig>

#include <QAbstractNativeEventFilter>
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QElapsedTimer>
#include <QFile>
#include <QPointer>
#include <QTimer>

#include <array>
#include <cstring>
#include <memory>
#include <unordered_map>
#include <vector>

#include <wayland-server-core.h>
#include <xcb/res.h>
#include <xcb/xcb.h>

using namespace KWin;

namespace
{

constexpr int PasteWindow = 2000; // ms in which a slow app may still act on the key press
constexpr int AnswerTime = 600000; // ms; bi-privacy itself gives up sooner, but other questions may come first
constexpr std::size_t MostRequests = 32; // of one app at a time; each holds a file open

using RequestData = void (*)(AbstractDataSource *, const QString &, FileDescriptor);

/*
    A copy of a class's table of virtual functions in which requestData is ours.

    KWin has no public place to stand between a reader and a source, and wrapping the
    source does not work: KWin would tell the app that its copy was replaced. The layout
    used here is that of the C++ ABI on Linux, the same that KWin itself is built with.
*/
struct Table {
    static constexpr std::size_t Before = 2, Slots = 40; // offset and type come before the functions
    std::array<void *, Before + Slots> words;
    void **original;

    void **functions()
    {
        return words.data() + Before;
    }
};

std::size_t slotOfRequestData()
{
    void (AbstractDataSource::*member)(const QString &, FileDescriptor) = &AbstractDataSource::requestData;
    std::array<std::uintptr_t, 2> raw;
    static_assert(sizeof(member) == sizeof(raw));
    std::memcpy(&raw, &member, sizeof(raw));
    return (raw[0] & 1) && raw[1] == 0 ? (raw[0] - 1) / sizeof(void *) : Table::Slots;
}

void **&tableOf(AbstractDataSource *source)
{
    return *reinterpret_cast<void ***>(source);
}

QString programOf(pid_t pid)
{
    return pid > 0 ? QFile::symLinkTarget(QStringLiteral("/proc/%1/exe").arg(pid)) : QString();
}

} // namespace

class ClipboardGuard : public Plugin, public InputEventSpy, public QAbstractNativeEventFilter
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.bi.Clipboard")

public:
    ClipboardGuard();
    ~ClipboardGuard() override;

    void keyboardKey(KeyboardKeyEvent *event) override;
    void pointerButton(PointerButtonEvent *event) override;
    bool nativeEventFilter(const QByteArray &eventType, void *message, qintptr *result) override;

public Q_SLOTS:
    Q_SCRIPTABLE void Clear()
    {
        forgetCopy();
        forgetSelection();
    }

private:
    struct Reader {
        const wl_client *client = nullptr; // only to compare: it may be gone already
        pid_t pid = 0;
        bool background = false; // through the protocol for clipboard managers, which needs no window
    };
    struct Request {
        QPointer<AbstractDataSource> source;
        QString mimeType;
        FileDescriptor target;
    };

    static void requested(AbstractDataSource *source, const QString &mimeType, FileDescriptor target);
    static void sawRequest(void *self, wl_protocol_logger_type direction, const wl_protocol_logger_message *message);

    void handle(AbstractDataSource *source, const QString &mimeType, FileDescriptor target);
    void pass(AbstractDataSource *source, const QString &mimeType, FileDescriptor target);
    void ask(Request request, pid_t pid);
    bool mayRead(AbstractDataSource *source, const Reader &reader) const;
    void guard(AbstractDataSource *source);
    void copied(AbstractDataSource *source, QTimer &timer);
    void loadSettings();
    void forgetCopy();
    void forgetSelection();
    void forgetInX11(const char *name);
    pid_t x11Reader() const;

    static ClipboardGuard *s_self;
    const std::size_t m_slot = slotOfRequestData();
    std::unordered_map<void **, std::unique_ptr<Table>> m_tables;
    std::vector<QPointer<AbstractDataSource>> m_guarded;
    wl_protocol_logger *m_logger = nullptr;
    Reader m_reader;
    xcb_window_t m_x11Window = XCB_WINDOW_NONE; // the window that wants a selection from KWin
    QElapsedTimer m_pasteKey, m_middleClick;
    QTimer m_forgetCopy, m_forgetSelection;
    KSharedConfig::Ptr m_config = KSharedConfig::openConfig(QStringLiteral("bi-privacy/settings"));
    KConfigWatcher::Ptr m_watcher = KConfigWatcher::create(m_config);
    bool m_ask = true;
    std::unordered_map<pid_t, std::vector<Request>> m_waiting;
};

ClipboardGuard *ClipboardGuard::s_self = nullptr;

ClipboardGuard::ClipboardGuard()
{
    s_self = this;
    loadSettings();
    connect(m_watcher.data(), &KConfigWatcher::configChanged, this, &ClipboardGuard::loadSettings);

    for (QTimer *timer : {&m_forgetCopy, &m_forgetSelection}) {
        timer->setSingleShot(true);
    }
    // Each for its own: marking some text must not shorten the life of a copied password.
    connect(&m_forgetCopy, &QTimer::timeout, this, &ClipboardGuard::forgetCopy);
    connect(&m_forgetSelection, &QTimer::timeout, this, &ClipboardGuard::forgetSelection);

    m_logger = wl_display_add_protocol_logger(*waylandServer()->display(), &ClipboardGuard::sawRequest, this);
    input()->installInputEventSpy(this);

    // The filter installed last is asked first, and KWin's own keeps what it handles. It
    // installs that when X11 starts, so come after it.
    qApp->installNativeEventFilter(this);
    connect(kwinApp(), &Application::x11ConnectionChanged, this, [this] {
        QTimer::singleShot(1000, this, [this] {
            qApp->removeNativeEventFilter(this);
            qApp->installNativeEventFilter(this);
        });
    });

    QDBusConnection::sessionBus().registerObject(QStringLiteral("/org/bi/Clipboard"), this, QDBusConnection::ExportScriptableSlots);

    SeatInterface *seat = waylandServer()->seat();
    connect(seat, &SeatInterface::selectionChanged, this, [this](AbstractDataSource *source) {
        copied(source, m_forgetCopy);
    });
    connect(seat, &SeatInterface::primarySelectionChanged, this, [this](AbstractDataSource *source) {
        copied(source, m_forgetSelection);
    });
    if (seat->selection()) {
        copied(seat->selection(), m_forgetCopy);
    }
    if (seat->primarySelection()) {
        copied(seat->primarySelection(), m_forgetSelection);
    }
}

ClipboardGuard::~ClipboardGuard()
{
    if (qApp) {
        qApp->removeNativeEventFilter(this);
    }
    for (const auto &source : m_guarded) {
        if (!source) {
            continue;
        }
        for (const auto &[original, table] : m_tables) {
            if (tableOf(source) == table->functions()) {
                tableOf(source) = original;
                break;
            }
        }
    }
    if (m_logger) {
        wl_protocol_logger_destroy(m_logger);
    }
    s_self = nullptr;
}

void ClipboardGuard::loadSettings()
{
    m_config->reparseConfiguration();
    const KConfigGroup group = m_config->group(QStringLiteral("Clipboard"));
    m_ask = group.readEntry("Ask", true);
    const int seconds = group.readEntry("ForgetAfter", 120);
    for (QTimer *timer : {&m_forgetCopy, &m_forgetSelection}) {
        const bool running = timer->isActive();
        timer->setInterval(std::max(seconds, 0) * 1000);
        if (seconds <= 0) {
            timer->stop();
        } else if (running) {
            timer->start();
        }
    }
    if (seconds > 0 && !m_forgetCopy.isActive() && waylandServer()->seat() && waylandServer()->seat()->selection()) {
        m_forgetCopy.start(); // switched on again while something is there
    }
}

void ClipboardGuard::keyboardKey(KeyboardKeyEvent *event)
{
    if (event->state == KeyboardKeyState::Released) {
        return;
    }
    if ((event->key == Qt::Key_V && event->modifiers & Qt::ControlModifier) || (event->key == Qt::Key_Insert && event->modifiers & Qt::ShiftModifier)
        || event->key == Qt::Key_Paste) {
        m_pasteKey.start();
    }
}

void ClipboardGuard::pointerButton(PointerButtonEvent *event)
{
    if (event->button == Qt::MiddleButton && event->state == PointerButtonState::Pressed) {
        m_middleClick.start();
    }
}

// Called for every request of every app, just before KWin acts on it. That is the only
// way to know who reads: requestData does not say.
void ClipboardGuard::sawRequest(void *self, wl_protocol_logger_type direction, const wl_protocol_logger_message *message)
{
    if (direction != WL_PROTOCOL_LOGGER_REQUEST) {
        return;
    }
    auto guard = static_cast<ClipboardGuard *>(self);
    guard->m_reader = {};
    if (std::strcmp(message->message->name, "receive") != 0) {
        return;
    }
    wl_client *client = wl_resource_get_client(message->resource);
    guard->m_reader.client = client;
    guard->m_reader.background = std::strstr(wl_resource_get_class(message->resource), "data_control") != nullptr;
    wl_client_get_credentials(client, &guard->m_reader.pid, nullptr, nullptr);
}

// The same for X11 apps: KWin asks for them, right when it handles this event.
bool ClipboardGuard::nativeEventFilter(const QByteArray &eventType, void *message, qintptr *)
{
    if (eventType == "xcb_generic_event_t") {
        const auto event = static_cast<const xcb_generic_event_t *>(message);
        const bool request = (event->response_type & ~0x80) == XCB_SELECTION_REQUEST;
        m_x11Window = request ? reinterpret_cast<const xcb_selection_request_event_t *>(event)->requestor : XCB_WINDOW_NONE;
    }
    return false;
}

pid_t ClipboardGuard::x11Reader() const
{
    xcb_connection_t *x11 = kwinApp()->x11Connection();
    if (!x11 || m_x11Window == XCB_WINDOW_NONE) {
        return 0;
    }
    // From the X server, which knows it from the connection. What a window says about
    // itself can be anything.
    const xcb_res_client_id_spec_t wanted = {m_x11Window, XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID};
    std::unique_ptr<xcb_res_query_client_ids_reply_t, decltype(&std::free)> reply(
        xcb_res_query_client_ids_reply(x11, xcb_res_query_client_ids(x11, 1, &wanted), nullptr), &std::free);
    if (reply) {
        for (auto id = xcb_res_query_client_ids_ids_iterator(reply.get()); id.rem; xcb_res_client_id_value_next(&id)) {
            if (id.data->spec.mask & XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID && xcb_res_client_id_value_value_length(id.data) > 0) {
                return *xcb_res_client_id_value_value(id.data);
            }
        }
    }
    return 0;
}

void ClipboardGuard::requested(AbstractDataSource *source, const QString &mimeType, FileDescriptor target)
{
    if (s_self) {
        s_self->handle(source, mimeType, std::move(target));
    }
}

void ClipboardGuard::handle(AbstractDataSource *source, const QString &mimeType, FileDescriptor target)
{
    Reader reader = std::exchange(m_reader, {});
    if (!reader.client) {
        // KWin asks on behalf of an X11 app, while the window of some X11 app is active.
        const Window *window = workspace()->activeWindow();
        reader.pid = x11Reader();
        reader.background = !window || reader.pid == 0 || window->pid() != reader.pid;
    }
    if (mayRead(source, reader)) {
        pass(source, mimeType, std::move(target));
    } else {
        ask({source, mimeType, std::move(target)}, reader.pid);
    }
}

bool ClipboardGuard::mayRead(AbstractDataSource *source, const Reader &reader) const
{
    if (!m_ask || (reader.client && source->client() == reader.client)) {
        return true;
    }
    if (!reader.background) {
        const QElapsedTimer &last = source == waylandServer()->seat()->primarySelection() ? m_middleClick : m_pasteKey;
        if ((last.isValid() && last.elapsed() < PasteWindow) || (m_pasteKey.isValid() && m_pasteKey.elapsed() < PasteWindow)) {
            return true;
        }
    }
    // The desktop itself keeps the clipboard history, and empties it when we do.
    return programOf(reader.pid) == QLatin1String("/usr/bin/plasmashell");
}

void ClipboardGuard::pass(AbstractDataSource *source, const QString &mimeType, FileDescriptor target)
{
    for (const auto &[original, table] : m_tables) {
        if (tableOf(source) == table->functions()) {
            reinterpret_cast<RequestData>(original[m_slot])(source, mimeType, std::move(target));
            return;
        }
    }
    source->requestData(mimeType, std::move(target));
}

void ClipboardGuard::ask(Request request, pid_t pid)
{
    // An app often wants the same copy in several forms; that is one question.
    auto &waiting = m_waiting[pid];
    if (waiting.size() >= MostRequests) {
        return;
    }
    waiting.push_back(std::move(request));
    if (waiting.size() > 1) {
        return;
    }
    QDBusMessage call = QDBusMessage::createMethodCall(QStringLiteral("org.bi.Privacy"), QStringLiteral("/org/bi/Privacy"), QStringLiteral("org.bi.Privacy"), QStringLiteral("Ask"));
    call << QStringLiteral("clipboard") << int(pid) << programOf(pid);
    auto watcher = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(call, AnswerTime), this);
    connect(watcher, &QDBusPendingCallWatcher::finished, this, [this, pid, watcher] {
        watcher->deleteLater();
        const QDBusPendingReply<bool> reply = *watcher;
        const bool yes = !reply.isError() && reply.value();
        std::vector<Request> requests = std::move(m_waiting[pid]);
        m_waiting.erase(pid);
        for (Request &each : requests) {
            if (yes && each.source) {
                pass(each.source, each.mimeType, std::move(each.target));
            } // else the target closes, and the app reads an empty clipboard
        }
    });
}

void ClipboardGuard::guard(AbstractDataSource *source)
{
    if (m_slot >= Table::Slots) {
        return;
    }
    void **current = tableOf(source);
    for (const auto &[original, table] : m_tables) {
        if (current == table->functions()) {
            return;
        }
    }
    auto &table = m_tables[current];
    if (!table) {
        table = std::make_unique<Table>();
        std::memcpy(table->words.data(), current - Table::Before, sizeof(table->words));
        table->original = current;
        table->functions()[m_slot] = reinterpret_cast<void *>(&ClipboardGuard::requested);
    }
    tableOf(source) = table->functions();
    std::erase_if(m_guarded, [](const auto &each) {
        return each.isNull();
    });
    m_guarded.emplace_back(source);
}

void ClipboardGuard::copied(AbstractDataSource *source, QTimer &timer)
{
    if (!source) {
        timer.stop();
        return;
    }
    guard(source);
    pid_t pid = 0;
    if (source->client()) {
        wl_client_get_credentials(source->client(), &pid, nullptr, nullptr);
    }
    // When an app closes, the desktop takes over what it had copied. That is not a new copy.
    if (timer.interval() > 0 && !(timer.isActive() && programOf(pid) == QLatin1String("/usr/bin/plasmashell"))) {
        timer.start();
    }
}

// X11 apps also pass their copies to each other directly.
void ClipboardGuard::forgetInX11(const char *name)
{
    xcb_connection_t *x11 = kwinApp()->x11Connection();
    if (!x11) {
        return;
    }
    std::unique_ptr<xcb_intern_atom_reply_t, decltype(&std::free)> atom(
        xcb_intern_atom_reply(x11, xcb_intern_atom(x11, true, std::strlen(name), name), nullptr), &std::free);
    if (atom && atom->atom) {
        xcb_set_selection_owner(x11, XCB_WINDOW_NONE, atom->atom, XCB_CURRENT_TIME);
        xcb_flush(x11);
    }
}

void ClipboardGuard::forgetSelection()
{
    m_forgetSelection.stop();
    waylandServer()->seat()->setPrimarySelection(nullptr, waylandServer()->display()->nextSerial());
    forgetInX11("PRIMARY");
}

void ClipboardGuard::forgetCopy()
{
    m_forgetCopy.stop();
    waylandServer()->seat()->setSelection(nullptr, waylandServer()->display()->nextSerial());
    forgetInX11("CLIPBOARD");
    QDBusConnection::sessionBus().asyncCall(QDBusMessage::createMethodCall(
        QStringLiteral("org.kde.klipper"), QStringLiteral("/klipper"), QStringLiteral("org.kde.klipper.klipper"), QStringLiteral("clearClipboardHistory")));
}

class ClipboardGuardFactory : public PluginFactory
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID PluginFactory_iid FILE "metadata.json")
    Q_INTERFACES(KWin::PluginFactory)

public:
    std::unique_ptr<Plugin> create() const override
    {
        return std::make_unique<ClipboardGuard>();
    }
};

#include "guard.moc"

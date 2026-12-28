// Letters that no key of the keyboard has, when they come from afar.
//
// The keyboard of a phone sends "ế", not the keys for it. The remote desktop server asks KWin for
// that letter. KWin lends it an unused key for a moment, and has the usual keys back before
// fcitx5 can hand the key on to the program, so nothing arrived. Here such a letter goes to
// the program as text, which needs no key. What the input method takes itself stays with it.
#include <fcitx-utils/key.h>
#include <fcitx/addonfactory.h>
#include <fcitx/addoninstance.h>
#include <fcitx/addonmanager.h>
#include <fcitx/event.h>
#include <fcitx/inputcontext.h>
#include <fcitx/instance.h>

namespace {

// The key that KWin lends (unmappedKeyCode in its src/backends/fakeinput), counted from 8 as xkb does.
constexpr int LENT = 247 + 8;

class Letters final : public fcitx::AddonInstance {
public:
    explicit Letters(fcitx::Instance *instance)
        : watch_(instance->watchEvent(fcitx::EventType::InputContextKeyEvent, fcitx::EventWatcherPhase::PostInputMethod, [](fcitx::Event &event) {
              auto &key = static_cast<fcitx::KeyEvent &>(event);
              const auto text = key.rawKey().code() == LENT ? fcitx::Key::keySymToUTF8(key.rawKey().sym()) : "";
              if (text.empty()) {
                  return;
              }
              if (!key.isRelease()) {
                  key.inputContext()->commitString(text);
              }
              key.filterAndAccept();
          })) {}

private:
    std::unique_ptr<fcitx::HandlerTableEntry<fcitx::EventHandler>> watch_;
};

class Factory final : public fcitx::AddonFactory {
    fcitx::AddonInstance *create(fcitx::AddonManager *manager) override { return new Letters(manager->instance()); }
};

} // namespace

FCITX_ADDON_FACTORY_V2(biletters, Factory)

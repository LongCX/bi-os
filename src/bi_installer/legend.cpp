// The installer writes the names of the partitions in black and their sizes in grey, whatever is
// behind them, and no style sheet reaches those two colours. This is loaded into it (LD_PRELOAD,
// see bi-install) and gives that one part of the window the colours of the rest.
#include <QColor>
#include <QPainter>
#include <QWidget>
#include <cstdlib>
#include <dlfcn.h>

// Not for the programs that the installer starts.
__attribute__((constructor)) static void onlyHere() { unsetenv("LD_PRELOAD"); }

void QPainter::setPen(const QColor &wanted)
{
    using SetPen = void (*)(QPainter *, const QColor &);
    static const auto set = reinterpret_cast<SetPen>(dlsym(RTLD_NEXT, "_ZN8QPainter6setPenERK6QColor"));
    QColor colour = wanted;
    // It is a view, which paints on a widget of its own inside.
    const auto *inside = dynamic_cast<const QWidget *>(device());
    if (inside && inside->parentWidget() && inside->parentWidget()->inherits("PartitionLabelsView")) {
        if (wanted == QColor(Qt::black))
            colour = inside->palette().color(QPalette::WindowText);
        else if (wanted == QColor(Qt::gray))
            colour = inside->palette().color(QPalette::PlaceholderText);
    }
    set(this, colour);
}

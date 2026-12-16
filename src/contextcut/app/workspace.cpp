/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "workspace.h"
#include "subtitledialog.h"
#include "activitydock.h"
#include "easymedia.h"
#include "workspacebar.h"
#include "contextcut/bridge/aibridgeserver.h"
#include "core.h"
#include "doc/kdenlivedoc.h"
#include "kdenlivesettings.h"
#include "mainwindow.h"
#include "monitor/monitor.h"
#include "monitor/monitormanager.h"
#include "monitor/videowidget.h"

#include <KActionCollection>
#include <KConfigGroup>
#include <KLocalizedString>
#include <KSharedConfig>
#include <KStandardAction>
#include <QAction>
#include <QApplication>
#include <QElapsedTimer>
#include <QFontDatabase>
#include <QGridLayout>
#include <QMenuBar>
#include <QPointer>
#include <QScopedValueRollback>
#include <utility>
#include <QTimer>
#include <QToolBar>
#include <kddockwidgets/LayoutSaver.h>
#include <kddockwidgets/MainWindow.h>
#include <kddockwidgets/core/DockWidget.h>

namespace ContextCut::Workspace {
namespace {

using Dock = KDDockWidgets::QtWidgets::DockWidget;
using Host = KDDockWidgets::QtWidgets::MainWindow;

QByteArray currentLayout()
{
    KDDockWidgets::LayoutSaver saver(KDDockWidgets::RestoreOption_AbsoluteFloatingDockWindows);
    return saver.serializeLayout();
}

KConfigGroup preferences()
{
    return KConfigGroup(KSharedConfig::openConfig(), QStringLiteral("ContextCutWorkspace"));
}

// Optional diagnostics for continuous playback. A seek starts a new sample.
// Do not retain frames or attach any playback callback in normal use.
void tracePreview(Monitor *monitor)
{
    auto *view = monitor ? monitor->findChild<VideoWidget *>() : nullptr;
    if (!view) {
        return;
    }
    QObject::connect(view, &VideoWidget::frameDisplayed, view,
                     [timer = QElapsedTimer(), first = -1, last = -1, count = 0](const SharedFrame &frame) mutable {
        const int position = frame.get_position();
        if (position == last) {
            return;
        }
        if (!timer.isValid() || position < last || timer.elapsed() > 1500) {
            timer.start();
            first = last = position;
            count = 0;
            return;
        }
        ++count;
        last = position;
        if (timer.elapsed() >= 1000) {
            qInfo("ContextCut preview frames=%d advanced=%d ms=%lld", count, last - first, static_cast<long long>(timer.restart()));
            first = last;
            count = 0;
        }
    });
}

// This object owns no document, media or player. Both workspaces use the same
// undo group and the very same Bin, TimelineTabs and Monitor widgets.
class Controller final : public QObject
{
public:
    explicit Controller(MainWindow *window, Host *host)
        : QObject(window)
        , m_window(window)
        , m_host(host)
    {
        auto *surface = new QWidget(window);
        surface->setObjectName(QStringLiteral("contextcutSurface"));
        auto *grid = new QGridLayout(surface);
        grid->setContentsMargins(0, 0, 0, 0);
        grid->setSpacing(0);
        m_bar = new WorkspaceBar(surface);
        m_rail = m_bar->createRail(surface);
        grid->addWidget(m_bar, 0, 0, 1, 2);
        grid->addWidget(m_rail, 1, 0);
        window->takeCentralWidget();
        grid->addWidget(host, 1, 1);
        grid->setColumnStretch(1, 1);
        grid->setRowStretch(1, 1);
        window->setCentralWidget(surface);
        host->show();
        surface->show();
        m_host->installEventFilter(this);
        if (qEnvironmentVariableIsSet("CONTEXTCUT_PERF")) {
            tracePreview(pCore->monitorManager()->projectMonitor());
        }
        m_bar->onAction = [this](const QString &key) { dispatch(key); };

        const auto updateUndo = [this] {
            auto *undo = action(QStringLiteral("edit_undo"));
            auto *redo = action(QStringLiteral("edit_redo"));
            m_bar->setUndoEnabled(undo && undo->isEnabled(), redo && redo->isEnabled());
        };
        for (auto *a : {action(QStringLiteral("edit_undo")), action(QStringLiteral("edit_redo"))}) {
            if (a) {
                connect(a, &QAction::changed, this, updateUndo);
            }
        }
        updateUndo();
        if (auto *server = AiBridgeServer::instance()) {
            connect(server, &AiBridgeServer::clientsChanged, this, [this, server] { m_bar->setConnected(server->authenticatedClients() > 0); });
            m_bar->setConnected(server->authenticatedClients() > 0);
        }
        connect(window, &QWidget::windowTitleChanged, this, [this] { updateName(); });
        updateName();
        m_bar->setEasy(false);
        m_bar->setActiveTool(QStringLiteral("media"));
        if (preferences().readEntry("Easy", true)) {
            switchMode(true);
        }
    }

private:
    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (watched == m_host && event->type() == QEvent::Resize && m_easy && !m_changing) {
            scheduleFit();
        }
        return QObject::eventFilter(watched, event);
    }

    // KDDockWidgets may initially apportion space from the saved Pro splitters.
    // Size once after layout, coalescing resize events and leaving manual divider drags alone.
    void scheduleFit()
    {
        if (m_fitPending) {
            return;
        }
        m_fitPending = true;
        QTimer::singleShot(0, this, [this] {
            m_fitPending = false;
            if (!m_easy || m_changing || pCore->closing) {
                return;
            }
            auto *bin = dock(QStringLiteral("project_bin"));
            auto *ai = dock(QStringLiteral("contextcut_outline"));
            const int w = m_host->width();
            if (ai && ai->isOpen() && !ai->isFloating()) {
                auto *controller = ai->asDockWidgetController();
                controller->resizeInLayout(qBound(300, w * 22 / 100, 368) - controller->sizeInLayout().width(), 0, 0, 0);
            }
            if (bin && bin->isOpen() && !bin->isFloating()) {
                auto *controller = bin->asDockWidgetController();
                controller->resizeInLayout(0, 0, qBound(215, w * 19 / 100, 320) - controller->sizeInLayout().width(), 0);
            }
        });
    }

    QAction *action(const QString &key) const { return m_window->actionCollection()->action(key); }

    void updateName()
    {
        const auto *doc = pCore->guiReady() && !pCore->closing ? pCore->currentDoc() : nullptr;
        const QString name = doc ? doc->url().fileName() : QString();
        m_bar->setProjectName(name.isEmpty() ? i18n("Dự án mới") : name);
    }

    void collectDocks()
    {
        m_docks.clear();
        // Hidden and floating dock windows have no MainWindow parent. Resolve
        // them only on a workspace change, never in the playback path.
        const auto widgets = QApplication::allWidgets();
        for (QWidget *widget : widgets) {
            if (auto *dock = qobject_cast<Dock *>(widget)) {
                m_docks.insert(dock->uniqueName(), dock);
            }
        }
    }

    Dock *dock(const QString &name) const { return m_docks.value(name); }

    void nativeChrome(bool hide)
    {
        if (hide) {
            const auto compact = [this](QWidget *w) {
                if (w && !w->isHidden()) {
                    m_chrome.append({w, w->minimumHeight(), w->maximumHeight()});
                    w->setFixedHeight(0);
                }
            };
            compact(m_window->menuBar());
            const auto bars = m_window->findChildren<QToolBar *>(QString(), Qt::FindDirectChildrenOnly);
            for (auto *bar : bars) {
                if (bar->orientation() == Qt::Horizontal) {
                    compact(bar);
                }
            }
        } else {
            for (const auto &old : std::as_const(m_chrome)) {
                if (old.widget) {
                    old.widget->setMinimumHeight(old.min);
                    old.widget->setMaximumHeight(old.max);
                }
            }
            m_chrome.clear();
        }
    }

    bool enter()
    {
        collectDocks();
        auto *timeline = dock(QStringLiteral("timeline"));
        auto *bin = dock(QStringLiteral("project_bin"));
        auto *project = dock(QStringLiteral("projectmonitor"));
        auto *activity = dock(QStringLiteral("contextcut_outline"));
        auto *props = dock(QStringLiteral("effect_stack"));
        if (!timeline || !bin || !project || !activity || !props) {
            qWarning("ContextCut: missing a required editing dock");
            return false;
        }
        const auto saved = currentLayout();
        if (saved.isEmpty()) {
            return false;
        }
        m_window->setProperty("contextcutProLayout", saved);
        m_window->setProperty("contextcutEasy", true);
        nativeChrome(true);
        for (auto it = m_docks.cbegin(); it != m_docks.cend(); ++it) {
            if (it.value() && it.value()->isOpen()) {
                it.value()->forceClose();
            }
        }
        static_cast<ActivityDock *>(activity->widget())->setEasyMode(true);
        m_oldTitle = props->title();
        props->setTitle(i18n("Thuộc tính"));
        const int h = qMax(350, m_host->height() * 58 / 100);
        const int w = qMax(960, m_host->width());
        m_host->addDockWidget(timeline, KDDockWidgets::Location_OnBottom);
        m_host->addDockWidget(project, KDDockWidgets::Location_OnTop, timeline, QSize(w, h));
        m_host->addDockWidget(bin, KDDockWidgets::Location_OnLeft, project, QSize(qBound(210, w * 19 / 100, 302), h));
        m_host->addDockWidget(activity, KDDockWidgets::Location_OnRight, project, QSize(qBound(304, w * 22 / 100, 362), h));
        activity->addDockWidgetAsTab(props);
        activity->setAsCurrentTab();
        setEasyMedia(m_window, true);
        Q_EMIT pCore->hideBars(true);
        return true;
    }

    bool leave()
    {
        setEasyMedia(m_window, false);
        auto *activity = dock(QStringLiteral("contextcut_outline"));
        auto *props = dock(QStringLiteral("effect_stack"));
        if (activity) {
            static_cast<ActivityDock *>(activity->widget())->setEasyMode(false);
        }
        if (props) {
            props->setTitle(m_oldTitle);
        }
        nativeChrome(false);
        const auto saved = m_window->property("contextcutProLayout").toByteArray();
        m_window->setProperty("contextcutEasy", false);
        KDDockWidgets::LayoutSaver saver(KDDockWidgets::RestoreOption_RelativeToMainWindow);
        if (!saver.restoreLayout(saved)) {
            qWarning("ContextCut: restoring the native editing layout");
            Q_EMIT pCore->loadLayoutById(QStringLiteral("editing"), false);
        }
        m_window->setProperty("contextcutProLayout", QVariant());
        Q_EMIT pCore->hideBars(!KdenliveSettings::showtitlebars());
        return true;
    }

    void switchMode(bool easy)
    {
        if (m_easy == easy || m_changing || pCore->closing) {
            return;
        }
        QScopedValueRollback guard(m_changing, true);
        QElapsedTimer elapsed;
        elapsed.start();
        const bool enabled = m_window->updatesEnabled();
        m_window->setUpdatesEnabled(false);
        if (easy ? enter() : leave()) {
            m_easy = easy;
            if (easy) {
                scheduleFit();
            }
            m_bar->setEasy(easy);
            m_bar->setActiveTool(QStringLiteral("media"));
            auto group = preferences();
            if (group.readEntry("Easy", true) != easy) {
                group.writeEntry("Easy", easy);
                group.sync();
            }
        }
        m_window->setUpdatesEnabled(enabled);
        if (qEnvironmentVariableIsSet("CONTEXTCUT_PERF")) {
            qInfo("ContextCut layout %s %lld us", m_easy ? "Easy" : "Pro", static_cast<long long>(elapsed.nsecsElapsed() / 1000));
        }
    }

    void openPanel(const QString &key, const QString &name)
    {
        if (!m_easy) {
            collectDocks();
        }
        if (auto *target = dock(name)) {
            if (m_easy && !target->isOpen()) {
                auto *anchor = dock(QStringLiteral("project_bin"));
                if (anchor && anchor->isOpen() && anchor != target) {
                    anchor->addDockWidgetAsTab(target);
                }
            }
            if (!target->isOpen()) {
                target->open();
            }
            target->raise();
            m_bar->setActiveTool(key);
        }
    }

    void dispatch(const QString &key)
    {
        if (m_changing || pCore->closing || !pCore->guiReady()) {
            return;
        }
        if (key == QLatin1String("audio_recognition")) {
            showSubtitleDialog(m_window);
            return;
        }
        if (key == QLatin1String("easy") || key == QLatin1String("pro")) {
            switchMode(key == QLatin1String("easy"));
            return;
        }
        static const QHash<QString, QString> panels{{QStringLiteral("media"), QStringLiteral("project_bin")},
                                                    {QStringLiteral("subtitles"), QStringLiteral("subtitles")},
                                                    {QStringLiteral("sound"), QStringLiteral("mixer")},
                                                    {QStringLiteral("effects"), QStringLiteral("effect_list")},
                                                    {QStringLiteral("color"), QStringLiteral("effect_stack")}};
        if (panels.contains(key)) {
            openPanel(key, panels.value(key));
            return;
        }
        static const QHash<QString, QString> actions{{QStringLiteral("help"), QStringLiteral("help_about_app")},
                                                     {QStringLiteral("settings"), QStringLiteral("options_configure")},
                                                     {QStringLiteral("title"), QStringLiteral("add_text_clip")},
                                                     {QStringLiteral("pov"), QStringLiteral("monitor_multitrack")},
                                                     {QStringLiteral("undo"), QStringLiteral("edit_undo")},
                                                     {QStringLiteral("redo"), QStringLiteral("edit_redo")}};
        if (QAction *a = action(actions.value(key, key)); a && a->isEnabled()) {
            a->trigger();
        } else {
            pCore->displayMessage(i18n("Thao tác này chưa sẵn sàng."), InformationMessage, 2500);
        }
    }

    struct Chrome {
        QPointer<QWidget> widget;
        int min;
        int max;
    };
    MainWindow *m_window;
    Host *m_host;
    WorkspaceBar *m_bar;
    QWidget *m_rail;
    QHash<QString, QPointer<Dock>> m_docks;
    QList<Chrome> m_chrome;
    QString m_oldTitle;
    bool m_easy{false};
    bool m_changing{false};
    bool m_fitPending{false};
};

} // namespace

void install(MainWindow *window)
{
    auto *host = qobject_cast<Host *>(window->centralWidget());
    if (!host) {
        return;
    }
    for (const auto *font : {"BeVietnamPro-Medium.ttf", "BeVietnamPro-SemiBold.ttf", "JetBrainsMono.ttf"}) {
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/") + QLatin1String(font));
    }
    // Finish native setup and allow the splitter to acquire its real dimensions first.
    QTimer::singleShot(0, window, [window, host] {
        if (!pCore->closing && window->centralWidget() == host) {
            new Controller(window, host);
        }
    });
}

QByteArray layoutForSave(MainWindow *window)
{
    const QByteArray pro = window->property("contextcutProLayout").toByteArray();
    return pro.isEmpty() ? currentLayout() : pro;
}
} // namespace ContextCut::Workspace

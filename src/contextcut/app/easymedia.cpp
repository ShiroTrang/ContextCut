/*
    SPDX-FileCopyrightText: 2026 ContextCut
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "easymedia.h"

#include "bin/bin.h"
#include "core.h"
#include "kdenlivesettings.h"
#include "mainwindow.h"

#include <KAcceleratorManager>
#include <KActionCollection>
#include <KLocalizedString>

#include <QAction>
#include <QBoxLayout>
#include <QIcon>
#include <QLabel>
#include <QLineEdit>
#include <QPointer>
#include <QToolBar>
#include <QToolButton>

namespace ContextCut {

namespace {

struct EasyState
{
    QPointer<QWidget> header;
    QPointer<Bin> bin;
    QPointer<QAction> nativeSearchAction; // toolbar action holding the native search line
    bool nativeSearchVisible = true;
    int originalBinMode = 0;              // KdenliveSettings::binMode() before Easy
    bool originalIconView = false;        // view actually shown before Easy
    int originalMinWidth = 0;
    bool easyIconView = true;             // Easy's own preference, kept for the session
    bool active = false;
};

EasyState &state()
{
    static EasyState s;
    return s;
}

const QString kStyle = QStringLiteral(
    "QWidget#ccEasyMediaHeader { background: #16191e; }"
    "QLabel { color: #E8EBEF; background: transparent; }"
    "QToolButton { background: #20252b; border: none; border-radius: 16px; }"
    "QToolButton:hover { background: #2a3038; }"
    "QToolButton:pressed, QToolButton:checked { background: #323a44; }"
    "QToolButton:focus { border: 1px solid #5b8def; }"
    "QLineEdit { background: #0e1013; color: #E8EBEF; border: none; border-radius: 7px;"
    " padding: 0 8px; min-height: 32px; selection-background-color: #3d5a8a; }"
    "QLineEdit:focus { border: 1px solid #5b8def; }");

QToolButton *makeRoundButton(QWidget *parent, const QString &icon, const QString &text)
{
    auto *b = new QToolButton(parent);
    b->setIcon(QIcon(icon));
    b->setIconSize(QSize(18, 18));
    b->setFixedSize(32, 32);
    b->setAutoRaise(true);
    b->setToolTip(text);
    b->setAccessibleName(text);
    b->setFocusPolicy(Qt::TabFocus);
    KAcceleratorManager::setNoAccel(b);
    return b;
}

QAction *action(MainWindow *window, const char *name)
{
    return window->actionCollection()->action(QLatin1String(name));
}

bool isIconView(MainWindow *window)
{
    QAction *icon = action(window, "bin_view_mode_icon");
    return icon && icon->isChecked();
}

// Switch the Bin view through its own action, then put the user's stored
// binMode back so Easy never changes the Pro preference.
void switchView(MainWindow *window, bool icon, int keepBinMode)
{
    if (isIconView(window) != icon) {
        if (QAction *a = action(window, icon ? "bin_view_mode_icon" : "bin_view_mode_tree")) {
            a->trigger();
        }
    }
    KdenliveSettings::setBinMode(keepBinMode);
}

void enable(MainWindow *window)
{
    EasyState &s = state();
    if (s.active || !pCore) {
        return;
    }
    Bin *bin = pCore->bin();
    auto *layout = bin ? qobject_cast<QVBoxLayout *>(bin->layout()) : nullptr;
    if (!layout) {
        return;
    }
    s.bin = bin;
    s.originalBinMode = KdenliveSettings::binMode();
    s.originalIconView = isIconView(window);
    s.originalMinWidth = bin->minimumWidth();

    auto *header = new QWidget(bin);
    header->setObjectName(QStringLiteral("ccEasyMediaHeader"));
    header->setAttribute(Qt::WA_StyledBackground, true);
    header->setStyleSheet(kStyle);
    QFont font(QStringLiteral("Be Vietnam Pro"));
    font.setPixelSize(13);
    header->setFont(font);

    auto *col = new QVBoxLayout(header);
    col->setContentsMargins(16, 8, 16, 8);
    col->setSpacing(8);

    auto *row = new QHBoxLayout;
    row->setSpacing(7);
    auto *title = new QLabel(QString::fromUtf8("Tư liệu"), header);
    QFont titleFont = font;
    titleFont.setPixelSize(15);
    titleFont.setWeight(QFont::DemiBold);
    title->setFont(titleFont);
    title->setAccessibleName(QString::fromUtf8("Tư liệu"));
    row->addWidget(title, 1);

    auto *folderBtn = makeRoundButton(header, QStringLiteral(":/contextcut/folder-plus.svg"), QString::fromUtf8("Tạo thư mục"));
    auto *addBtn = makeRoundButton(header, QStringLiteral(":/contextcut/plus.svg"), QString::fromUtf8("Thêm tư liệu"));
    row->addWidget(folderBtn);
    row->addWidget(addBtn);
    col->addLayout(row);

    auto *row2 = new QHBoxLayout;
    row2->setSpacing(7);
    auto *search = new QLineEdit(header);
    search->setPlaceholderText(QString::fromUtf8("Tìm tư liệu"));
    search->setAccessibleName(QString::fromUtf8("Tìm tư liệu"));
    search->setClearButtonEnabled(true);
    search->addAction(QIcon(QStringLiteral(":/contextcut/search.svg")), QLineEdit::LeadingPosition);
    row2->addWidget(search, 1);

    auto *gridBtn = makeRoundButton(header, QStringLiteral(":/contextcut/layout-grid.svg"), QString::fromUtf8("Xem dạng lưới"));
    gridBtn->setCheckable(true);
    row2->addWidget(gridBtn);
    col->addLayout(row2);

    // Native actions: Add Clip / Create Folder (same enabled state and behaviour).
    auto bindAction = [](QToolButton *btn, QAction *a) {
        if (!a) {
            btn->setEnabled(false);
            return;
        }
        btn->setEnabled(a->isEnabled());
        QObject::connect(btn, &QToolButton::clicked, a, &QAction::trigger);
        QObject::connect(a, &QAction::enabledChanged, btn, &QWidget::setEnabled);
    };
    bindAction(addBtn, action(window, "add_clip"));
    bindAction(folderBtn, action(window, "create_folder"));

    // Search: mirror the native search line, which keeps the Bin's own filtering.
    QLineEdit *native = bin->searchLine();
    if (native) {
        search->setText(native->text());
        QObject::connect(search, &QLineEdit::textChanged, native, [native](const QString &t) {
            if (native->text() != t) {
                native->setText(t);
            }
        });
        QObject::connect(native, &QLineEdit::textChanged, search, [search](const QString &t) {
            if (search->text() != t) {
                search->setText(t);
            }
        });
        if (auto *tb = bin->findChild<QToolBar *>(QString(), Qt::FindDirectChildrenOnly)) {
            const auto acts = tb->actions();
            for (QAction *a : acts) {
                if (tb->widgetForAction(a) == native) {
                    s.nativeSearchAction = a;
                    s.nativeSearchVisible = a->isVisible();
                    a->setVisible(false); // equivalent search lives in the header
                    break;
                }
            }
        }
    } else {
        search->setVisible(false); // no fake search if the native one is missing
    }

    // View toggle: Bin's own icon/tree actions; binMode setting untouched.
    if (QAction *iconAct = action(window, "bin_view_mode_icon")) {
        QObject::connect(iconAct, &QAction::toggled, gridBtn, &QToolButton::setChecked);
        QObject::connect(gridBtn, &QToolButton::clicked, header, [window](bool checked) {
            state().easyIconView = checked;
            switchView(window, checked, state().originalBinMode);
        });
    } else {
        gridBtn->setVisible(false);
    }

    layout->insertWidget(0, header);
    bin->setMinimumWidth(qMax(s.originalMinWidth, 210));
    s.header = header;
    s.active = true;

    switchView(window, s.easyIconView, s.originalBinMode);
    gridBtn->setChecked(isIconView(window));
}

void disable(MainWindow *window)
{
    EasyState &s = state();
    if (!s.active) {
        return;
    }
    s.active = false;
    if (s.header) {
        s.easyIconView = isIconView(window);
        if (s.bin && s.bin->layout()) {
            s.bin->layout()->removeWidget(s.header);
        }
        s.header->hide();
        s.header->deleteLater();
    }
    if (s.nativeSearchAction) {
        s.nativeSearchAction->setVisible(s.nativeSearchVisible);
    }
    if (s.bin) {
        s.bin->setMinimumWidth(s.originalMinWidth);
    }
    switchView(window, s.originalIconView, s.originalBinMode);
    s.header.clear();
    s.nativeSearchAction.clear();
    s.bin.clear();
}

} // namespace

void setEasyMedia(MainWindow *window, bool easy)
{
    if (!window) {
        return;
    }
    if (easy) {
        enable(window);
    } else {
        disable(window);
    }
}

} // namespace ContextCut

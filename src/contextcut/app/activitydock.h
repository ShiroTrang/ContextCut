/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include <QIcon>
#include <QJsonArray>
#include <QList>
#include <QTabWidget>
#include <QTimer>

class QLabel;
class MainWindow;
class QPushButton;
class QScrollArea;
class QSplitter;
class QStackedWidget;
class QTextBrowser;
class QTreeWidget;
class QVBoxLayout;

namespace ContextCut {

class EasyCard;

/** The existing outline and project-scoped AI review share one dock and one layout entry. */
class ActivityDock final : public QTabWidget
{
public:
    explicit ActivityDock(MainWindow *window);
    QSize sizeHint() const override;

    /** Easy shows a single review sidebar; Pro (default) keeps the History and Outline tabs. */
    void setEasyMode(bool easy);
    bool easyMode() const { return m_easyMode; }

protected:
    void showEvent(QShowEvent *event) override;
    void hideEvent(QHideEvent *event) override;
    void resizeEvent(QResizeEvent *event) override;
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    void refresh();
    void rebuildPro();
    void showSelection();
    void review(const QString &id, bool keep);
    void seek(const QString &id);
    QString selectedId() const;

    void buildEasy();
    void rebuildEasy();
    void showEasyCard(int row);
    void selectEasy(const QString &id);
    void showEasyOutline(bool outline);
    void updateEasyHeader();
    void updateEasyCompact();
    bool easyReviewShown() const;

    QTimer m_timer;
    QJsonArray m_entries;
    QString m_sequence;
    int m_duration{-1};
    bool m_proDirty{true};
    QWidget *m_proHistory;
    QWidget *m_outline;
    QLabel *m_connection;
    QPushButton *m_latest;
    QLabel *m_empty;
    QSplitter *m_splitter;
    QTreeWidget *m_history;
    QTextBrowser *m_details;
    QLabel *m_feedback;
    QPushButton *m_seek;
    QPushButton *m_keep;
    QPushButton *m_undo;

    // Easy mode, built on first use.
    bool m_easyMode{false};
    bool m_easyDirty{true};
    bool m_easyAll{false};
    bool m_easyCompact{false};
    int m_easySeekWidth{0};
    int m_easyPending{0};
    QString m_easyFocus; // explicit user choice; empty follows the newest pending batch
    QString m_easyAuto;
    QString m_easyShown;
    QWidget *m_easy{nullptr};
    QStackedWidget *m_easyStack{nullptr};
    QScrollArea *m_easyScroll{nullptr};
    QLabel *m_easyTitle{nullptr};
    QPushButton *m_easyOutline{nullptr};
    EasyCard *m_easyCard{nullptr};
    QLabel *m_easyCardTitle{nullptr};
    QLabel *m_easyCardMeta{nullptr};
    QLabel *m_easyCardReason{nullptr};
    QLabel *m_easyCardOps{nullptr};
    QLabel *m_easyFeedback{nullptr};
    QPushButton *m_easySeek{nullptr};
    QPushButton *m_easyUndo{nullptr};
    QPushButton *m_easyKeep{nullptr};
    QLabel *m_easySection{nullptr};
    QVBoxLayout *m_easyRows{nullptr};
    QList<QWidget *> m_easyRowWidgets;
    QPushButton *m_easyAllButton{nullptr};
    QLabel *m_easyEmpty{nullptr};
    QIcon m_iconOutline;
    QIcon m_iconReview;
    QIcon m_iconKept;
    QIcon m_iconPending;
    QIcon m_iconUndone;
};

} // namespace ContextCut

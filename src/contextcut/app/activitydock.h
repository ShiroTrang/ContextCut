/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include <QJsonArray>
#include <QTabWidget>
#include <QTimer>

class QLabel;
class MainWindow;
class QPushButton;
class QSplitter;
class QTextBrowser;
class QTreeWidget;

namespace ContextCut {

/** The existing outline and project-scoped AI review share one dock and one layout entry. */
class ActivityDock final : public QTabWidget
{
public:
    explicit ActivityDock(MainWindow *window);
    QSize sizeHint() const override;

protected:
    void showEvent(QShowEvent *event) override;
    void hideEvent(QHideEvent *event) override;
    void resizeEvent(QResizeEvent *event) override;

private:
    void refresh();
    void showSelection();
    void review(bool keep);
    void seek();
    QString selectedId() const;

    QTimer m_timer;
    QJsonArray m_entries;
    QString m_sequence;
    int m_duration{-1};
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
};

} // namespace ContextCut

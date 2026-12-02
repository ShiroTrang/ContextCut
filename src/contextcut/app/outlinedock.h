/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include <QFileSystemWatcher>
#include <QJsonObject>
#include <QPointer>
#include <QTimer>
#include <QWidget>
#include <functional>
#include <utility>

class KdenliveDoc;
class QLabel;
class MainWindow;
class QPushButton;

namespace ContextCut {

class OutlineTable;

class OutlineDock : public QWidget
{
public:
    explicit OutlineDock(MainWindow *window);

private:
    using Edit = std::function<bool(int, QJsonObject &)>;

    void reload();
    void updateWatches();
    void showOutline(const QString &hint = {}, bool keepSelection = false);
    void updateButtons();
    void saveEdit(const Edit &edit);
    void setStatus(const QString &status, bool allProposed = false);
    void preview();
    bool checkProject();

    QPointer<KdenliveDoc> m_document;
    QMetaObject::Connection m_documentDestroyed;
    QFileSystemWatcher m_watcher;
    QTimer m_reloadTimer;
    QString m_projectFolder;
    QString m_companionFolder;
    QString m_outlinePath;
    QJsonObject m_outline;
    std::pair<int, int> m_fps{};

    QLabel *m_header;
    QLabel *m_hint;
    QLabel *m_status;
    OutlineTable *m_table;
    QPushButton *m_approve;
    QPushButton *m_reject;
    QPushButton *m_approveAll;
    QPushButton *m_preview;
};

} // namespace ContextCut

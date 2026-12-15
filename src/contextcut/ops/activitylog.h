/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include "undohelper.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <QString>

namespace ContextCut::ActivityLog {

// GUI thread only. Entries belong to the open project and are returned newest first.
QJsonArray entries();
QJsonObject status(const QString &batchId);
bool keep(const QString &batchId);
bool undo(const QString &batchId);

// BatchApplier holds this during edits that can process events (including media loading).
class BatchEdit
{
public:
    BatchEdit();
    ~BatchEdit();
    BatchEdit(const BatchEdit &) = delete;
    BatchEdit &operator=(const BatchEdit &) = delete;
};

// Push an already-applied edit with its review details as one undo command.
QString push(const Fun &undo, const Fun &redo, const QString &label, const QString &reason, const QJsonArray &ops, int start, const QString &sequence);

} // namespace ContextCut::ActivityLog

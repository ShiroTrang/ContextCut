// SPDX-FileCopyrightText: 2026 ContextCut contributors
// SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
#pragma once

#include <QJsonObject>
#include <QObject>
#include <QProcess>
#include <QSet>
#include <QTimer>

namespace ContextCut {

class SetupBackend final : public QObject
{
    Q_OBJECT
public:
    explicit SetupBackend(QObject *parent = nullptr);
    void start();
    void apply(const QString &id);
    void cancel();
    static QString projectDir();
    static bool showIfNeeded(bool requested, bool automatic);

Q_SIGNALS:
    void progress(int percent, const QString &message);
    void ready(const QJsonObject &report);
    void failure(const QString &message);
    void applied(const QString &id, bool ok, const QString &message);

private:
    enum class Step { Idle, Sync, Detect, Nvidia, Report, Apply };
    void sync(bool nvidia);
    void run(Step step, const QStringList &arguments);
    void done(bool ok);
    void fail(const QString &message);
    QProcess m_process;
    QTimer m_timeout;
    Step m_step{Step::Idle};
    QString m_uv;
    QString m_id;
    QSet<QString> m_choices;
};
} // namespace ContextCut

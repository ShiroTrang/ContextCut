// SPDX-FileCopyrightText: 2026 ContextCut contributors
// SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
#include "setupbackend.h"
#include "setupwizard.h"
#include "kdenlivesettings.h"

#include <KConfigGroup>
#include <KSharedConfig>
#include <QApplication>
#include <QDir>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QStandardPaths>

namespace ContextCut {

QString SetupBackend::projectDir()
{
    QDir bin(QCoreApplication::applicationDirPath());
    const auto portable = bin.absoluteFilePath(QStringLiteral("../contextcut-ai"));
    return QDir::cleanPath(QFileInfo::exists(portable + QStringLiteral("/uv.lock")) ? portable
                            : bin.absoluteFilePath(QStringLiteral("../../contextcut-ai")));
}

bool SetupBackend::showIfNeeded(bool requested, bool automatic)
{
    const auto project = projectDir();
    const bool portable = QFileInfo::exists(QCoreApplication::applicationDirPath() + QStringLiteral("/uv.exe"));
    KConfigGroup prefs(KSharedConfig::openConfig(), QStringLiteral("ContextCutWorkspace"));
    if (!requested && (!automatic || !portable ||
        (prefs.readEntry("SetupRoot", QString()) == project && QFileInfo::exists(project + QStringLiteral("/.venv/Scripts/python.exe"))))) {
        return false;
    }
    const auto oldProfile = KdenliveSettings::default_profile();
    const auto keepAlive = QApplication::quitOnLastWindowClosed();
    QApplication::setQuitOnLastWindowClosed(false);
    SetupBackend backend;
    SetupWizard wizard(&backend, prefs.readEntry("Easy", true), oldProfile.isEmpty() ? QStringLiteral("atsc_1080p_60") : oldProfile);
    const bool finished = wizard.exec() == QDialog::Accepted;
    QApplication::setQuitOnLastWindowClosed(keepAlive);
    backend.cancel();
    if (finished) {
        prefs.writeEntry("Easy", wizard.easy());
        prefs.writeEntry("SetupRoot", project);
        prefs.sync();
        if (!wizard.profile().isEmpty() && wizard.profile() != oldProfile) {
            KdenliveSettings::setDefault_profile(wizard.profile());
            KdenliveSettings::self()->save();
        }
    }
    return true;
}

SetupBackend::SetupBackend(QObject *parent)
    : QObject(parent)
{
    m_uv = QCoreApplication::applicationDirPath() + QStringLiteral("/uv.exe");
    if (!QFileInfo::exists(m_uv)) {
        m_uv = QStandardPaths::findExecutable(QStringLiteral("uv"));
    }
    auto env = QProcessEnvironment::systemEnvironment();
    for (const auto *key : {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "PYTHONHOME", "PYTHONPATH"}) {
        env.remove(QLatin1String(key));
    }
    env.insert(QStringLiteral("PYTHONUTF8"), QStringLiteral("1"));
    env.insert(QStringLiteral("PYTHONDONTWRITEBYTECODE"), QStringLiteral("1"));
    m_process.setProcessEnvironment(env);
    m_process.setStandardInputFile(QProcess::nullDevice());
    m_timeout.setSingleShot(true);
    connect(&m_timeout, &QTimer::timeout, this, [this] {
        m_process.kill();
        fail(tr("Quá thời gian chờ. Kiểm tra kết nối mạng rồi thử lại."));
    });
    connect(&m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) {
            fail(tr("Không mở được uv hoặc Python. Kiểm tra thư mục đã giải nén."));
        }
    });
    connect(&m_process, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) {
        done(status == QProcess::NormalExit && code == 0);
    });
}

void SetupBackend::start()
{
    if (m_step != Step::Idle || m_process.state() != QProcess::NotRunning) {
        return;
    }
    m_choices.clear();
    if (m_uv.isEmpty() || !QFileInfo::exists(projectDir() + QStringLiteral("/uv.lock"))) {
        Q_EMIT failure(tr("Thiếu uv hoặc contextcut-ai. Giải nén đầy đủ rồi thử lại."));
        return;
    }
    sync(false);
}

void SetupBackend::sync(bool nvidia)
{
    Q_EMIT progress(nvidia ? 62 : 12, nvidia ? tr("Đang cài thư viện CUDA") : tr("Đang chuẩn bị Python 3.11 và thư viện âm thanh"));
    QStringList args{QStringLiteral("sync"), QStringLiteral("--frozen"), QStringLiteral("--python"), QStringLiteral("3.11"),
                     QStringLiteral("--inexact"), QStringLiteral("--no-dev"), QStringLiteral("--extra"), QStringLiteral("analysis")};
    if (!nvidia) {
        for (auto *package : {"nvidia-cublas-cu12", "nvidia-cudnn-cu12", "nvidia-cuda-nvrtc-cu12"}) {
            args << QStringLiteral("--no-install-package") << QLatin1String(package);
        }
    }
    run(nvidia ? Step::Nvidia : Step::Sync, args);
}

void SetupBackend::run(Step step, const QStringList &arguments)
{
    m_step = step;
    const bool install = step == Step::Sync || step == Step::Nvidia;
    m_timeout.start(install ? 1800000 : 90000);
    const auto dir = projectDir();
    m_process.setWorkingDirectory(install ? dir : dir + QStringLiteral("/src"));
    if (install) {
        m_process.start(m_uv, arguments);
    } else {
        QStringList args{QStringLiteral("-X"), QStringLiteral("utf8"), QStringLiteral("-m"), QStringLiteral("contextcut_ai.setup_service")};
        m_process.start(dir + QStringLiteral("/.venv/Scripts/python.exe"), args + arguments);
    }
}

void SetupBackend::apply(const QString &id)
{
    if (m_step != Step::Idle || !m_choices.contains(id)) {
        Q_EMIT applied(id, false, tr("Hãy kiểm tra lại cấu hình trước khi kết nối."));
        return;
    }
    m_id = id;
    run(Step::Apply, {QStringLiteral("apply"), id});
}

void SetupBackend::done(bool ok)
{
    m_timeout.stop();
    if (m_step == Step::Idle) {
        return;
    }
    const auto data = QJsonDocument::fromJson(m_process.readAllStandardOutput()).object();
    const bool install = m_step == Step::Sync || m_step == Step::Nvidia;
    // Never expose arbitrary subprocess output, which may contain credentials or private config.
    const auto stderrData = m_process.readAllStandardError();
    if (!ok || (!install && data.isEmpty())) {
        if (install) {
            fail(stderrData.contains("Access is denied") ? tr("Không có quyền ghi. Hãy giải nén vào thư mục riêng có quyền ghi.")
                 : tr("Chưa cài được thư viện. Kiểm tra mạng, dung lượng trống và quyền ghi rồi thử lại."));
        } else {
            fail(data.value(QStringLiteral("error")).toString(tr("Không kiểm tra được môi trường Python. Hãy thử lại.")));
        }
        return;
    }
    const auto step = m_step;
    m_step = Step::Idle;
    if (step == Step::Sync) {
        Q_EMIT progress(50, tr("Đang kiểm tra khả năng tăng tốc CUDA"));
        run(Step::Detect, {QStringLiteral("cuda")});
    } else if (step == Step::Detect && data.value(QStringLiteral("cuda")).toBool()) {
        sync(true);
    } else if (step == Step::Detect || step == Step::Nvidia) {
        Q_EMIT progress(85, tr("Đang thử mã hóa H.264 và tìm ứng dụng trợ lý"));
        run(Step::Report, {QStringLiteral("report")});
    } else if (step == Step::Report) {
        const auto clients = data.value(QStringLiteral("clients")).toArray();
        for (const auto &client : clients) {
            const auto item = client.toObject();
            if (item.value(QStringLiteral("available")).toBool()) {
                m_choices.insert(item.value(QStringLiteral("id")).toString());
            }
        }
        Q_EMIT progress(100, tr("Đã kiểm tra xong"));
        Q_EMIT ready(data);
    } else {
        m_choices.remove(m_id);
        Q_EMIT applied(m_id, true, data.value(QStringLiteral("message")).toString());
    }
}

void SetupBackend::fail(const QString &message)
{
    m_timeout.stop();
    const auto step = m_step;
    m_step = Step::Idle;
    if (step == Step::Apply) {
        Q_EMIT applied(m_id, false, message);
    } else if (step != Step::Idle) {
        Q_EMIT failure(message);
    }
}

void SetupBackend::cancel()
{
    m_timeout.stop();
    m_step = Step::Idle;
    m_choices.clear();
    if (m_process.state() != QProcess::NotRunning) {
        m_process.kill();
        m_process.waitForFinished(1500);
    }
}
} // namespace ContextCut

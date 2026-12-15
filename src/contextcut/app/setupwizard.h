/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include <QDialog>
#include <QJsonObject>
#include <QList>
#include <QPointer>
#include <QString>

class QComboBox;
class QKeyEvent;
class QLabel;
class QPlainTextEdit;
class QScrollArea;

namespace ContextCut {

class SetupBackend;

namespace setupui {
class PillButton;
class IconWidget;
class ThinBar;
class CheckRow;
class ClientRow;
class InfoCard;
class ElidedLabel;
} // namespace setupui

/**
 * First run dialog (Figma "08 / Lần đầu sử dụng", node 10:2): welcome, machine check, AI client setup.
 *
 * Runs before Core exists: talks only to SetupBackend. One panel at a time, fixed header and footer,
 * the body scrolls. Every client change is written only after the user previews it and presses the
 * button for that change. accept() is only reachable from the clients page; reject() skips this run.
 */
class SetupWizard final : public QDialog
{
public:
    SetupWizard(SetupBackend *backend, bool easy, const QString &profile, QWidget *parent = nullptr);
    ~SetupWizard() override;

    bool easy() const;
    QString profile() const;

    void reject() override;

protected:
    void keyPressEvent(QKeyEvent *event) override;

private:
    enum class Page { Welcome, Check, Clients };
    enum class Op { None, Start, Apply };
    enum class CheckState { Idle, Running, Ready, Failed, Cancelled };

    struct Change
    {
        QString id;
        QString client;
        QString target;
        QString summary;
        QString preview;
        bool available{false};
        bool applied{false};
        bool failed{false};
        bool cancelled{false};
        QString message;
        setupui::ClientRow *row{nullptr};
    };

    QWidget *buildWelcome(const QString &profile, bool easy);
    QWidget *buildCheck();
    QWidget *buildClients();

    void showPage(Page page);
    void refresh();
    void refreshPreview();
    void refreshRow(const Change &change);
    void rebuildClientRows(const QJsonObject &report);
    Change *find(const QString &id);
    bool anyApplied() const;

    void primaryClicked();
    void secondaryClicked();
    void showMenu();

    void startCheck();
    void applyPending();
    void cancelOperation();
    void toggleChange(const QString &id);

    void onProgress(int percent, const QString &message);
    void onReady(const QJsonObject &report);
    void onFailure(const QString &message);
    void onApplied(const QString &id, bool ok, const QString &message);

    QPointer<SetupBackend> m_backend;
    Page m_page{Page::Welcome};
    Op m_op{Op::None};
    CheckState m_checkState{CheckState::Idle};
    QString m_applyId;
    QString m_pendingId;
    QString m_lastId;
    QList<Change> m_changes;

    // Frame.
    setupui::IconWidget *m_headerIcon{nullptr};
    QLabel *m_headerTitle{nullptr};
    setupui::PillButton *m_more{nullptr};
    QScrollArea *m_scroll{nullptr};
    setupui::PillButton *m_secondary{nullptr};
    setupui::PillButton *m_primary{nullptr};
    QWidget *m_pages[3]{nullptr, nullptr, nullptr};

    // Welcome.
    QComboBox *m_mode{nullptr};
    QComboBox *m_profile{nullptr};

    // Machine check.
    setupui::CheckRow *m_python{nullptr};
    setupui::CheckRow *m_gpu{nullptr};
    setupui::CheckRow *m_encoder{nullptr};
    setupui::CheckRow *m_disk{nullptr};
    QLabel *m_progressMessage{nullptr};
    QLabel *m_progressPercent{nullptr};
    setupui::ThinBar *m_progressBar{nullptr};
    setupui::InfoCard *m_errorCard{nullptr};

    // Clients.
    QWidget *m_rowsHost{nullptr};
    QLabel *m_noClients{nullptr};
    QWidget *m_previewCard{nullptr};
    QLabel *m_previewPlaceholder{nullptr};
    QLabel *m_previewTitle{nullptr};
    QLabel *m_previewSummary{nullptr};
    setupui::ElidedLabel *m_previewTarget{nullptr};
    QPlainTextEdit *m_previewText{nullptr};
    QLabel *m_previewStatus{nullptr};
    QLabel *m_clientsNote{nullptr};
};

} // namespace ContextCut

/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

#include <QPointer>
#include <QRect>
#include <QString>
#include <QWidget>

#include <functional>

namespace ContextCut {

namespace detail {
class PillButton;
class SegmentBox;
} // namespace detail

/**
 * Project bar of the Easy workspace (Figma "28 / Dễ", node 20:3) plus the quick tool rail (node 20:45).
 *
 * Pure view: every click only calls onAction(key); state comes back through the setters.
 * All painting is local to these widgets (no style sheets, no application palette changes).
 * Keys: easy, pro, undo, redo, add_clip, audio_recognition, project_render, project_settings,
 * settings, help, and rail tools media, subtitles, pov, title, sound (+ effects, color in Pro).
 */
class WorkspaceBar final : public QWidget
{
public:
    explicit WorkspaceBar(QWidget *parent);
    ~WorkspaceBar() override;

    void setEasy(bool easy);
    void setProjectName(const QString &name);
    void setConnected(bool connected);
    void setUndoEnabled(bool undo, bool redo);
    void setActiveTool(const QString &key);
    /** Builds the left tool rail, owned by @p parent. Call once; the bar keeps it in sync. */
    QWidget *createRail(QWidget *parent);

    std::function<void(const QString &)> onAction;

    QSize sizeHint() const override;
    QSize minimumSizeHint() const override;

protected:
    void paintEvent(QPaintEvent *event) override;
    void resizeEvent(QResizeEvent *event) override;

private:
    struct Plan
    {
        int required{0};
        bool brand{true};
        bool crumbFull{true};
        bool secondaryCompact{false};
        bool primaryCompact{false};
        int mutedX{0};
        int chevronX{0};
        QRect crumb, segment, undo, redo, import, subtitles, render;
    };

    Plan plan(int level, int width) const;
    void relayout();
    void syncRail();
    void trigger(const QString &key);

    detail::PillButton *m_crumb;
    detail::SegmentBox *m_mode;
    detail::PillButton *m_easyButton;
    detail::PillButton *m_proButton;
    detail::PillButton *m_undo;
    detail::PillButton *m_redo;
    detail::PillButton *m_import;
    detail::PillButton *m_subtitles;
    detail::PillButton *m_render;
    QPointer<QWidget> m_rail;

    Plan m_plan;
    bool m_easy{true};
    bool m_connected{false};
    QString m_projectName;
    QString m_activeTool;
};

} // namespace ContextCut

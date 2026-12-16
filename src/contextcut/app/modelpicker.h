// SPDX-FileCopyrightText: 2026 ContextCut contributors
// SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
#pragma once

#include <QString>

#include <functional>

class QWidget;

namespace ContextCut {

/**
 * Shows the subtitle model picker (Figma 43:2). One persistent, non-modal window per
 * @p parent (main window); calling again raises it and replaces the callback. A running
 * download keeps going while the window is hidden. @p onSelected fires only after the
 * user explicitly sets a model as default (or confirms the current default); ids are raw
 * model names. The window owns the callback and only calls it from its own slots, so
 * callers must guard anything they capture (e.g. QPointer).
 */
void showModelPicker(QWidget *parent, std::function<void(const QString &id, const QString &name)> onSelected);

} // namespace ContextCut

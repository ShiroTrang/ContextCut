/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

class MainWindow;
class QByteArray;

namespace ContextCut::Workspace {
void install(MainWindow *window);
QByteArray layoutForSave(MainWindow *window);
}

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
# Windows 10/11. Run in a fresh PowerShell process on a disposable p1-gate project
# launched with --config. Leave full screen mirror OFF and start in Easy mode.
param([Parameter(Mandatory)][int]$AppPid, [ValidateRange(1, 30)][int]$Cycles = 6)
$ErrorActionPreference = 'Stop'
$app = Get-Process -Id $AppPid
$command = (Get-CimInstance Win32_Process -Filter "ProcessId=$AppPid").CommandLine
if ($app.ProcessName -ne 'contextcut' -or $command -notmatch '--config\s' -or $command -notmatch 'p1-gate\.kdenlive') {
    throw 'Expected a ContextCut p1-gate test instance with separate settings'
}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class PreviewThread {
    [DllImport("kernel32.dll")] static extern IntPtr OpenThread(uint rights, bool inherit, uint tid);
    [DllImport("kernel32.dll")] static extern int GetThreadDescription(IntPtr thread, out IntPtr desc);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr p);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    public static string Name(uint id) {
        var h = OpenThread(0x0800, false, id); // THREAD_QUERY_LIMITED_INFORMATION
        if (h == IntPtr.Zero) return "";
        try {
            IntPtr p;
            if (GetThreadDescription(h, out p) < 0) return "";
            try { return Marshal.PtrToStringUni(p); }
            finally { LocalFree(p); }
        } finally { CloseHandle(h); }
    }
}
'@
function Measure-PreviewThreads {
    $app.Refresh()
    $renderers = @($app.Threads | Where-Object { [PreviewThread]::Name($_.Id) -eq 'FrameRenderer' })
    "FrameRenderer $($renderers.Count), working set $([Math]::Round($app.WorkingSet64 / 1MB, 1)) MiB"
    if ($renderers.Count -ne 2) { throw 'Expected one renderer per monitor' }
}
function Select-WorkspaceMode([string]$Name) {
    $app.Refresh()
    if ($app.MainWindowTitle -notlike 'p1-gate /*') { throw 'Expected a clean p1-gate fixture' }
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($app.MainWindowHandle)
    $condition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $Name)
    $item = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
    if (!$item -or $item.Current.IsOffscreen -or !$item.Current.IsEnabled) { throw "Missing button $Name" }
    $pattern = $null
    if ($item.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) {
        $pattern.Invoke()
    } else {
        $item.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
    }
    Start-Sleep -Milliseconds 1100
    Measure-PreviewThreads
}
# Assemble Vietnamese UI names without depending on the system code page in Windows PowerShell.
$mode = "Ch$([char]0x1ebf) $([char]0x111)$([char]0x1ed9)"
Measure-PreviewThreads
for ($i = 0; $i -lt $Cycles; $i++) {
    Select-WorkspaceMode "$mode Pro"
    Select-WorkspaceMode "$mode D$([char]0x1ec5)"
}

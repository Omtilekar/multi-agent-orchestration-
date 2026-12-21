# Notification hook: show a Windows toast when Claude Code needs you.
# Reads the hook JSON from stdin. Never blocks Claude: always exits 0.
try {
    $raw = [Console]::In.ReadToEnd()
    $msg = "Claude Code needs your input"
    if ($raw) {
        $data = $raw | ConvertFrom-Json
        if ($data.message) { $msg = [string]$data.message }
    }

    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
        [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
    $texts = $template.GetElementsByTagName("text")
    $texts.Item(0).AppendChild($template.CreateTextNode("Claude Code - local-harness")) | Out-Null
    $texts.Item(1).AppendChild($template.CreateTextNode($msg)) | Out-Null
    $toast = [Windows.UI.Notifications.ToastNotification]::new($template)
    $appId = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
} catch {
    [Console]::Beep(880, 200)
}
exit 0

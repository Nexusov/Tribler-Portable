"""Windows UI Automation for Chromium and Gecko tab strips."""

# Only inspect browser tab strips. Grouped tabs can have a suffix in their accessible name.
SELECT_TAB = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$type = [System.Windows.Automation.ControlType]
$chromium = [System.Windows.Automation.PropertyCondition]::new($element::ClassNameProperty, 'Chrome_WidgetWin_1')
$gecko = [System.Windows.Automation.PropertyCondition]::new($element::ClassNameProperty, 'MozillaWindowClass')
$browser = [System.Windows.Automation.OrCondition]::new($chromium, $gecko)
$strip = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $type::Tab)
$item = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $type::TabItem)
$marker = 'Tribler [' + $env:TRIBLER_TAB_MARKER + ']'
# The browser and the launcher receive the acknowledgment concurrently.
foreach ($attempt in 1..2) {
    if ($attempt -gt 1) {
        Start-Sleep -Milliseconds 150
    }
    foreach ($window in $element::RootElement.FindAll($scope::Children, $browser)) {
        try {
            $tabs = $window.FindFirst($scope::Descendants, $strip)
            if (!$tabs) {
                continue
            }
            foreach ($tab in $tabs.FindAll($scope::Descendants, $item)) {
                $name = $tab.Current.Name
                if ($name.Contains($marker)) {
                    $pattern = $null
                    if ($tab.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) {
                        $pattern.Select()
                        exit 0
                    }
                    if ($tab.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) {
                        $pattern.Invoke()
                        exit 0
                    }
                }
            }
        } catch {
            # A browser window can close during enumeration.
            continue
        }
    }
}
exit 1
"""

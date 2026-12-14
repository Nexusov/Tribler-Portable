# Windows PowerShell 5.1. The ordinary client and maintenance menu stay unelevated.
function Get-TriblerRulePrefix([string] $Program) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Program.ToUpperInvariant())
        $id = [BitConverter]::ToString($sha.ComputeHash($bytes), 0, 12).Replace('-', '')
        return "Tribler Portable $id"
    } finally {
        $sha.Dispose()
    }
}

function Get-TriblerRuleState($Policy, [string] $Program, [string] $Prefix) {
    $profiles = $Policy.CurrentProfileTypes -band 6
    $state = @{ Managed = 0; Blocked = $false; Covered = $false; DialogOnly = $false }
    $tcp = $udp = 0
    foreach ($rule in $Policy.Rules) {
        if ($rule.ApplicationName -ne $Program -or $rule.Direction -ne 1) { continue }
        if ($rule.Name -in "$Prefix TCP", "$Prefix UDP") { $state.Managed++ }
        if (!$rule.Enabled -or !($rule.Profiles -band 6)) { continue }
        if ($rule.Action -eq 0) {
            $state.Blocked = $true
            continue
        }
        if ($rule.Protocol -in 6, 256) { $tcp = $tcp -bor $rule.Profiles }
        if ($rule.Protocol -in 17, 256) { $udp = $udp -bor $rule.Profiles }
    }
    $state.Covered = $profiles -ne 0 -and ($tcp -band $udp -band $profiles) -eq $profiles
    if ($state.Covered -and !$state.Managed -and !$state.Blocked) {
        # COM exposes display names. Only the policy store distinguishes Windows dialog rules by ID.
        $filters = @(Get-NetFirewallApplicationFilter -Program $Program -PolicyStore ActiveStore -ErrorAction SilentlyContinue |
            Where-Object Program -eq $Program)
        $state.DialogOnly = $filters.Count -gt 0 -and !($filters.InstanceID -notmatch '^(TCP|UDP) Query User\{')
    }
    return $state
}

# Only this operation runs as administrator. Do not start the portable executable as admin.
function Edit-TriblerRules {
    param($Policy, [string] $Program, [string] $Prefix, [bool] $Remove)
    $names = @(($Prefix + ' TCP'), ($Prefix + ' UDP'))
    $owned = @{}
    foreach ($rule in $Policy.Rules) {
        if ($rule.Name -notin $names) { continue }
        if ($rule.ApplicationName -ne $Program -or $rule.Direction -ne 1 -or $rule.Action -ne 1 -or
            $owned.ContainsKey($rule.Name)) {
            throw 'Conflicting firewall rule.'
        }
        $owned[$rule.Name] = $rule
    }
    if ($Remove) {
        foreach ($name in $owned.Keys) { $Policy.Rules.Remove($name) }
        return
    }

    $added = @()
    try {
        foreach ($protocol in 'TCP','UDP') {
            $name = $Prefix + ' ' + $protocol
            if ($owned.ContainsKey($name)) { continue }
            $rule = New-Object -ComObject HNetCfg.FWRule
            $rule.Name = $name
            $rule.ApplicationName = $Program
            $rule.Protocol = if ($protocol -eq 'TCP') { 6 } else { 17 }
            $rule.Direction = 1
            $rule.Profiles = 6
            $rule.Action = 1
            $rule.Enabled = $true
            $Policy.Rules.Add($rule)
            $added += $name
        }
    } catch {
        foreach ($name in $added) { $Policy.Rules.Remove($name) }
        throw
    }
}

function Request-TriblerRuleChange([string] $Program, [string] $Prefix, [bool] $Remove) {
    # A path may contain quotes, dollar signs or non-ASCII characters. Pass it as data only.
    $pathData = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Program))
    $operation = if ($Remove) { '$true' } else { '$false' }
    $command = @"
& {
    ${function:Edit-TriblerRules}
} (New-Object -ComObject HNetCfg.FwPolicy2) ([Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('$pathData'))) '$Prefix' $operation
"@
    $shell = "$env:SystemRoot\System32\WindowsPowerShell\v1.0"
    $process = Start-Process "$shell\powershell.exe" -Verb RunAs -WindowStyle Hidden -WorkingDirectory $shell -PassThru -Wait -ArgumentList (
        '-NoProfile -NonInteractive -Command "' + '$ErrorActionPreference=''Stop''; ' + $command + '"')
    if ($process.ExitCode) { throw 'Windows could not change firewall rules.' }
}

function Invoke-TriblerFirewall([string] $Action, [string] $Program) {
    $policy = New-Object -ComObject HNetCfg.FwPolicy2
    $prefix = Get-TriblerRulePrefix $Program
    $state = Get-TriblerRuleState $policy $Program $prefix
    $remove = $Action -eq 'FirewallRemove'
    $auto = $Action -eq 'FirewallOffer'
    if ($Action -eq 'FirewallStatus') {
        Write-Host $Program
        Write-Host "Rules managed by this copy: $($state.Managed)"
        if ($state.Blocked) { Write-Host 'An existing block rule takes priority.' }
        elseif ($state.DialogOnly) { Write-Host 'Only Windows dialog rules found. Choose 8 if Windows keeps asking.' }
        elseif ($state.Covered) { Write-Host 'TCP and UDP rules found for the current network.' }
        else { Write-Host 'No matching pair of TCP and UDP rules for the current network.' }
        return 0
    }
    if ($auto -and ($state.Blocked -or !($policy.CurrentProfileTypes -band 6))) { return 0 }
    if ($auto -and $state.Covered -and !$state.DialogOnly) { return 0 }
    if ($remove -and !$state.Managed) {
        Write-Host 'This copy has no rules to remove.'
        return 0
    }
    if (!$remove -and $state.Blocked) { throw 'Review the existing block rule in Windows Firewall first.' }
    if (!$remove -and $state.Managed -eq 2) {
        Write-Host 'Both rules already exist. Check their status in Windows Firewall.'
        return 0
    }

    $question = if ($remove) {
        "Remove the Windows Firewall rules created by Tribler Portable for this path?"
    } elseif ($state.DialogOnly) {
        "Windows already has automatic rules. If it keeps asking, add explicit rules for incoming TCP and UDP on private and public networks?"
    } else {
        "Allow incoming TCP and UDP connections on private and public networks for this copy?"
    }
    $question += "`n`n$Program`n`nWindows may ask for administrator approval."
    if ($auto) {
        $question += "`nChoose No to continue without setup. You can run Maintenance.cmd later."
        $popup = New-Object -ComObject WScript.Shell
        # Yes/No, question icon, default No. An unattended launch must still finish.
        if ($popup.Popup($question, 60, 'Tribler Portable - Windows Firewall', 292) -ne 6) { return 10 }
    } elseif ((Read-Host "$question [y/N]") -ne 'y') {
        return 0
    }

    try {
        Request-TriblerRuleChange $Program $prefix $remove
    } catch {
        if (!$auto) { throw }
        [void]$popup.Popup('Setup was not completed. You can retry from Maintenance.cmd.', 10, 'Tribler Portable', 48)
        return 10
    }
    Write-Host 'Windows Firewall rules updated.'
    return 0
}

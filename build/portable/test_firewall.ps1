param([string] $Folder)
$ErrorActionPreference = 'Stop'
. "$Folder\Firewall.ps1"
$program = "$Folder\Tribler.exe"
$prefix = Get-TriblerRulePrefix $program
$rules = [Collections.Generic.List[object]]::new()
$policy = [pscustomobject]@{ CurrentProfileTypes = 6; Rules = $rules }
Add-Member -InputObject $rules -MemberType ScriptMethod -Name Remove -Force -Value {
    foreach ($item in $this) {
        if ($item.Name -eq $args[0]) {
            $this.RemoveAt($this.IndexOf($item))
            return
        }
    }
    throw 'Unexpected removal'
}

# Exercise the exact administrator command with a disposable in-memory policy.
function New-Object([string] $ComObject) {
    if ($ComObject -eq 'HNetCfg.FwPolicy2') { return $policy }
    if ($ComObject -eq 'WScript.Shell') {
        $popup = [pscustomobject]@{}
        Add-Member -InputObject $popup -MemberType ScriptMethod -Name Popup -Value { return $answer }
        return $popup
    }
    if ($ComObject -ne 'HNetCfg.FWRule') { throw 'Unexpected COM class' }
    return Microsoft.PowerShell.Utility\New-Object -ComObject HNetCfg.FWRule
}

function Start-Process {
    param($FilePath, $Verb, $WindowStyle, $WorkingDirectory, [switch] $PassThru, [switch] $Wait, $ArgumentList)
    if ($Verb -ne 'RunAs' -or $FilePath -ne "$PSHOME\powershell.exe") { throw 'Unexpected elevation' }
    if ($ArgumentList -notmatch '(?s)-Command "([^"]+)"$') { throw 'Invalid command quoting' }
    & ([scriptblock]::Create($Matches[1]))
    return @{ ExitCode = 0 }
}

$answer = 7
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 10 -or $rules.Count) { throw 'Decline changed rules' }
if ((Get-TriblerRulePrefix $program.ToLowerInvariant()) -ne $prefix) { throw 'Case mismatch' }
if ((Get-TriblerRulePrefix "$Folder\other\Tribler.exe") -eq $prefix) { throw 'Different folder' }
$answer = 6
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 0) { throw 'Setup failed' }
Request-TriblerRuleChange $program $prefix $false
$state = Get-TriblerRuleState $policy $program $prefix
if ($rules.Count -ne 2 -or $state.Managed -ne 2 -or !$state.Covered) { throw 'Expected two rules' }
foreach ($rule in $rules) {
    if ($rule.ApplicationName -ne $program -or $rule.Profiles -ne 6 -or $rule.Action -ne 1 -or
        $rule.Direction -ne 1 -or !$rule.Enabled) { throw 'Unexpected scope' }
}
$answer = 7
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 0) { throw 'Already configured' }
$rules[0].Enabled = $false
if ((Get-TriblerRuleState $policy $program $prefix).Covered) { throw 'Disabled rule' }
$rules.Add([pscustomobject]@{Name='Other'; Direction=1; ApplicationName=$program; Protocol=6; Profiles=6; Action=0; Enabled=$true})
if (!(Get-TriblerRuleState $policy $program $prefix).Blocked) { throw 'Block ignored' }
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 0) { throw 'Prompt despite existing block' }
Request-TriblerRuleChange $program $prefix $true
if ($rules.Count -ne 1 -or $rules[0].Name -ne 'Other') { throw 'Foreign rule affected' }

# The Windows access dialog can keep reusing its own pair and prompting at each launch.
function Get-NetFirewallApplicationFilter {
    param($Program, $PolicyStore)
    foreach ($id in $filterIds) { @{ Program = $Program; InstanceID = $id } }
}
$rules[0].Action = 1
$rules.Add([pscustomobject]@{Name='Other'; Direction=1; ApplicationName=$program; Protocol=17; Profiles=6; Action=1; Enabled=$true})
$filterIds = @("TCP Query User{A}$program", "UDP Query User{B}$program")
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 10) { throw 'Missing repair offer for Windows dialog rules' }
$filterIds += @('Manual-in-TCP', 'Manual-in-UDP')
if ((Invoke-TriblerFirewall FirewallOffer $program) -ne 0) { throw 'Prompt despite manual rules' }

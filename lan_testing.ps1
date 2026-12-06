
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("start", "stop", "status")]
    [string]$Action,

    [string]$LanIP,

    [string]$TrustedNetworkName
)

$ErrorActionPreference = "Stop"

# =====================================================
# QUEUEBEE TEMPORARY LAN TESTING
# =====================================================

$Root = $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"

$Python = Join-Path $Backend "venv\Scripts\python.exe"

$LanSettings = Join-Path `
    $Backend "backend\lan_test_settings.py"

$NextCli = Join-Path `
    $Frontend "node_modules\next\dist\bin\next"

$RuleName = "QueueBee-Temporary-LAN-3000"

$StateFile = Join-Path `
    $Root ".lan-testing-state.json"

$Schema = "QueueBee-LAN-v2"

# =====================================================
# ADMINISTRATOR CHECK
# =====================================================

$Identity = `
    [Security.Principal.WindowsIdentity]::GetCurrent()

$Principal = New-Object `
    Security.Principal.WindowsPrincipal($Identity)

if (-not $Principal.IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)) {
    throw "Run PowerShell as Administrator."
}

# =====================================================
# STATE MANAGEMENT
# =====================================================

function Save-State($State) {

    $TempFile = "$StateFile.tmp"

    $State |
        ConvertTo-Json -Depth 8 |
        Set-Content -Path $TempFile -Encoding UTF8

    Move-Item `
        -Path $TempFile `
        -Destination $StateFile `
        -Force
}

function Read-State {

    if (-not (Test-Path $StateFile)) {
        return $null
    }

    return (
        Get-Content $StateFile -Raw |
        ConvertFrom-Json
    )
}

function New-ProcessRecord($Process) {

    return [ordered]@{
        Id = $Process.Id
        Name = $Process.ProcessName
        StartTicks = (
            $Process.StartTime.ToUniversalTime().Ticks
        ).ToString()
    }
}

function Get-TrackedProcess($Record) {

    $Process = Get-Process `
        -Id ([int]$Record.Id) `
        -ErrorAction SilentlyContinue

    if (-not $Process) {
        return $null
    }

    $Ticks = (
        $Process.StartTime.ToUniversalTime().Ticks
    ).ToString()

    if (
        $Process.ProcessName -ne $Record.Name -or
        $Ticks -ne [string]$Record.StartTicks
    ) {
        return $null
    }

    return $Process
}

# =====================================================
# FIREWALL MANAGEMENT
# =====================================================

function Remove-LanFirewallRule {

    $Rule = Get-NetFirewallRule `
        -Name $RuleName `
        -ErrorAction SilentlyContinue

    if ($Rule) {

        Remove-NetFirewallRule -Name $RuleName

        Write-Host `
            "Temporary LAN firewall rule removed." `
            -ForegroundColor Green
    }
}

# =====================================================
# SAFE PROCESS SHUTDOWN
# =====================================================

function Stop-TrackedProcess($Record) {

    $Process = Get-TrackedProcess $Record

    if (-not $Process) {
        return
    }

    $ProcessId = $Process.Id

    Write-Host "Stopping $($Record.Name) PID $ProcessId"

    try {

        & taskkill.exe /PID $ProcessId /T /F |
            Out-Host

    } catch {

        Write-Warning $_.Exception.Message
    }

    # Wait for actual process termination.
    # Do not mistake delayed termination for failure.

    $Deadline = (Get-Date).AddSeconds(10)

    do {

        Start-Sleep -Milliseconds 250

        $Remaining = Get-TrackedProcess $Record

        if (-not $Remaining) {

            Write-Host `
                "PID $ProcessId stopped." `
                -ForegroundColor Green

            return
        }

    } while ((Get-Date) -lt $Deadline)

    throw "Managed PID $ProcessId did not terminate."
}

function Stop-ManagedSession($State) {

    if (-not $State) {
        return
    }

    if ($State.Schema -ne $Schema) {
        throw (
            "Legacy or unknown LAN state detected. " +
            "Automatic process termination refused."
        )
    }

    $Failures = @()

    foreach ($Record in $State.Processes) {

        try {

            Stop-TrackedProcess $Record

        } catch {

            $Failures += $_.Exception.Message
        }
    }

    if ($Failures.Count -gt 0) {

        throw ($Failures -join "`n")
    }

    if (Test-Path $StateFile) {

        Remove-Item $StateFile -Force
    }

    if (Test-Path "$StateFile.tmp") {

        Remove-Item "$StateFile.tmp" -Force
    }
}

function Stop-LanTesting {

    Write-Host "`nStopping QueueBee LAN testing..."

    # Remove external access before stopping servers.

    Remove-LanFirewallRule

    $State = Read-State

    Stop-ManagedSession $State

    Write-Host "`nLAN TESTING: OFF" `
        -ForegroundColor Green
}

# =====================================================
# STATUS
# =====================================================

function Show-Status {

    Write-Host "`n=== QUEUEBEE LAN STATUS ===" `
        -ForegroundColor Cyan

    Write-Host "`nFirewall profiles:"

    Get-NetFirewallProfile -PolicyStore ActiveStore |
        Select-Object Name, Enabled |
        Format-Table -AutoSize |
        Out-Host

    $Rule = Get-NetFirewallRule `
        -Name $RuleName `
        -ErrorAction SilentlyContinue

    if ($Rule) {

        Write-Host "`nTemporary rule: PRESENT" `
            -ForegroundColor Yellow

        $Rule |
            Select-Object Name, Enabled, Profile |
            Format-Table -AutoSize |
            Out-Host

    } else {

        Write-Host "`nTemporary rule: ABSENT" `
            -ForegroundColor Green
    }

    Write-Host "`nPort listeners:"

    $Listeners = @(
        Get-NetTCPConnection `
            -State Listen `
            -ErrorAction SilentlyContinue |
        Where-Object {
            $_.LocalPort -in @(3000, 8000)
        }
    )

    if ($Listeners.Count -gt 0) {

        $Listeners |
            Select-Object `
                LocalAddress, LocalPort, OwningProcess |
            Format-Table -AutoSize |
            Out-Host

    } else {

        Write-Host "No listeners on ports 3000 or 8000."
    }

    $State = Read-State

    if ($State) {

        Write-Host "`nManaged state: PRESENT" `
            -ForegroundColor Yellow

        $State |
            ConvertTo-Json -Depth 8 |
            Out-Host

    } else {

        Write-Host "`nManaged state: ABSENT" `
            -ForegroundColor Green
    }
}

# =====================================================
# SERVER READINESS CHECK
# =====================================================


function Test-ProcessTreeMembership(
    [int]$RootProcessId,
    [int]$ListenerProcessId
) {

    $CurrentId = $ListenerProcessId
    $Visited = @{}

    while ($CurrentId -gt 0) {

        if ($CurrentId -eq $RootProcessId) {
            return $true
        }

        if ($Visited.ContainsKey($CurrentId)) {
            return $false
        }

        $Visited[$CurrentId] = $true

        $ProcessInfo = Get-CimInstance `
            -ClassName Win32_Process `
            -Filter "ProcessId = $CurrentId" `
            -ErrorAction SilentlyContinue

        if (-not $ProcessInfo) {
            return $false
        }

        $ParentId = [int]$ProcessInfo.ParentProcessId

        if ($ParentId -le 0) {
            return $false
        }

        $ParentInfo = Get-CimInstance `
            -ClassName Win32_Process `
            -Filter "ProcessId = $ParentId" `
            -ErrorAction SilentlyContinue

        if (-not $ParentInfo) {
            return $false
        }

        # Protect against reused parent process IDs.
        if (
            $ParentInfo.CreationDate -gt
            $ProcessInfo.CreationDate
        ) {
            return $false
        }

        $CurrentId = $ParentId
    }

    return $false
}


function Wait-Listener(
    [int]$ProcessId,
    [string]$Address,
    [int]$Port
) {

    $RootProcess = Get-Process `
        -Id $ProcessId `
        -ErrorAction SilentlyContinue

    if (-not $RootProcess) {
        throw "Server PID $ProcessId is not running."
    }

    $RootStartTicks = (
        $RootProcess.StartTime.ToUniversalTime().Ticks
    )

    $Deadline = (Get-Date).AddSeconds(60)

    do {

        $Process = Get-Process `
            -Id $ProcessId `
            -ErrorAction SilentlyContinue

        if (-not $Process) {
            throw "Server PID $ProcessId exited early."
        }

        if (
            $Process.StartTime.ToUniversalTime().Ticks `
                -ne $RootStartTicks
        ) {
            throw "Server process identity changed."
        }

        $Listeners = @(
            Get-NetTCPConnection `
                -State Listen `
                -LocalPort $Port `
                -ErrorAction SilentlyContinue |
            Where-Object {
                $_.LocalAddress -eq $Address
            }
        )

        foreach ($Listener in $Listeners) {

            $ListenerId = [int]$Listener.OwningProcess

            $IsManaged = Test-ProcessTreeMembership `
                $ProcessId `
                $ListenerId

            if ($IsManaged) {

                Write-Host `
                    "Listening: ${Address}:${Port}" `
                    -ForegroundColor Green

                Write-Host `
                    "Managed root PID: $ProcessId"

                Write-Host `
                    "Actual listener PID: $ListenerId"

                return
            }
        }

        Start-Sleep -Milliseconds 500

    } while ((Get-Date) -lt $Deadline)

    Write-Host "`nListener diagnostics:" `
        -ForegroundColor Yellow

    Get-NetTCPConnection `
        -State Listen `
        -LocalPort $Port `
        -ErrorAction SilentlyContinue |
    Select-Object `
        LocalAddress, LocalPort, OwningProcess |
    Format-Table -AutoSize |
    Out-Host

    throw "Server listener not ready: ${Address}:${Port}"
}


# =====================================================
# START LAN TESTING
# =====================================================

function Start-LanTesting {

    if (-not $LanIP -or -not $TrustedNetworkName) {

        throw "LanIP and TrustedNetworkName are required."
    }

    if (Test-Path $StateFile) {

        throw (
            "Existing LAN state detected. " +
            "Run status and stop first."
        )
    }

    if (Get-NetFirewallRule `
        -Name $RuleName `
        -ErrorAction SilentlyContinue) {

        throw "Old LAN firewall rule detected. Run stop first."
    }

    # Validate all required project files.

    foreach ($Path in @(
        $Python,
        $LanSettings,
        $NextCli,
        (Join-Path $Backend "manage.py"),
        (Join-Path $Frontend "package.json")
    )) {

        if (-not (Test-Path $Path)) {

            throw "Required file missing: $Path"
        }
    }

    $Node = (Get-Command node.exe).Source
    $Npm = (Get-Command npm.cmd).Source

    # All firewall profiles must remain enabled.

    $DisabledProfiles = @(
        Get-NetFirewallProfile -PolicyStore ActiveStore |
        Where-Object {
            $_.Enabled -ne "True"
        }
    )

    if ($DisabledProfiles.Count -gt 0) {

        throw "Firewall profiles must remain enabled."
    }

    # Verify selected local IPv4 address.

    $IPConfig = @(
        Get-NetIPAddress `
            -AddressFamily IPv4 `
            -IPAddress $LanIP `
            -ErrorAction Stop
    )

    if ($IPConfig.Count -ne 1) {

        throw "LAN IP could not be uniquely verified."
    }

    $IPConfig = $IPConfig[0]

    # Verify trusted network identity.

    $Network = @(
        Get-NetConnectionProfile `
            -InterfaceIndex $IPConfig.InterfaceIndex
    )

    if ($Network.Count -ne 1) {

        throw "Network profile could not be verified."
    }

    $Network = $Network[0]

    if ($Network.Name -ne $TrustedNetworkName) {

        throw (
            "Unexpected network: " +
            $Network.Name
        )
    }

    $FirewallProfile = switch (
        [string]$Network.NetworkCategory
    ) {
        "Private" { "Private" }
        "Public" { "Public" }
        "DomainAuthenticated" { "Domain" }
        default { throw "Unsupported network category." }
    }

    # Ensure both ports are available.

    $ExistingListeners = @(
        Get-NetTCPConnection `
            -State Listen `
            -ErrorAction SilentlyContinue |
        Where-Object {
            $_.LocalPort -in @(3000, 8000)
        }
    )

    if ($ExistingListeners.Count -gt 0) {

        $ExistingListeners |
            Select-Object `
                LocalAddress, LocalPort, OwningProcess |
            Format-Table -AutoSize |
            Out-Host

        throw "Ports 3000 or 8000 are already in use."
    }

    Write-Host "`n=== QUEUEBEE LAN START ===" `
        -ForegroundColor Cyan

    Write-Host "Network: $($Network.Name)"
    Write-Host "Profile: $FirewallProfile"
    Write-Host "LAN IP: $LanIP"
    Write-Host "Interface: $($IPConfig.InterfaceAlias)"

    # Save current shell environment.

    $PreviousEnvironment = @{}

    $Variables = @(
        "QB_LAN_IP",
        "DJANGO_API_ORIGIN",
        "NEXT_PUBLIC_DEMO_MODE",
        "QB_BROWSER_DIST_DIR"
    )

    foreach ($Name in $Variables) {

        $PreviousEnvironment[$Name] = (
            [Environment]::GetEnvironmentVariable(
                $Name, "Process"
            )
        )
    }

    $State = [ordered]@{
        Schema = $Schema
        LanIP = $LanIP
        Network = $TrustedNetworkName
        StartedAt = (Get-Date).ToString("o")
        Processes = @()
    }

    try {

        $env:QB_LAN_IP = $LanIP
        $env:DJANGO_API_ORIGIN = "http://127.0.0.1:8000"
        $env:NEXT_PUBLIC_DEMO_MODE = "false"

        Remove-Item Env:QB_BROWSER_DIST_DIR `
            -ErrorAction SilentlyContinue

        # Build real backend-connected frontend.

        Write-Host "`nBuilding frontend..."

        Push-Location $Frontend

        try {

            & $Npm run build

            if ($LASTEXITCODE -ne 0) {

                throw "Frontend production build failed."
            }

        } finally {

            Pop-Location
        }

        Save-State $State

        # Start Django on loopback only.

        Write-Host "`nStarting Django backend..."

        $BackendProcess = Start-Process `
            -FilePath $Python `
            -WorkingDirectory $Backend `
            -ArgumentList @(
                "manage.py",
                "runserver",
                "127.0.0.1:8000",
                "--noreload",
                "--settings=backend.lan_test_settings"
            ) `
            -PassThru

        $State.Processes += (
            New-ProcessRecord $BackendProcess
        )

        Save-State $State

        Wait-Listener `
            $BackendProcess.Id `
            "127.0.0.1" `
            8000

        # Start Next.js on selected LAN IP only.

        Write-Host "`nStarting Next.js frontend..."

        $QuotedNextCli = '"' + $NextCli + '"'

        $FrontendProcess = Start-Process `
            -FilePath $Node `
            -WorkingDirectory $Frontend `
            -ArgumentList @(
                $QuotedNextCli,
                "start",
                "--hostname",
                $LanIP,
                "--port",
                "3000"
            ) `
            -PassThru

        $State.Processes += (
            New-ProcessRecord $FrontendProcess
        )

        Save-State $State

        Wait-Listener `
            $FrontendProcess.Id `
            $LanIP `
            3000

        # Allow only local-subnet access to Next.js
        # through the selected network interface.

        New-NetFirewallRule `
            -Name $RuleName `
            -DisplayName $RuleName `
            -Direction Inbound `
            -Action Allow `
            -Enabled True `
            -Protocol TCP `
            -LocalAddress $LanIP `
            -LocalPort 3000 `
            -RemoteAddress LocalSubnet `
            -InterfaceAlias $IPConfig.InterfaceAlias `
            -Program $Node `
            -Profile $FirewallProfile |
            Out-Null

        Write-Host "`nLAN TESTING: ON" `
            -ForegroundColor Green

        Write-Host "Open on mobile: http://${LanIP}:3000"

        Write-Host "Backend: loopback only."

        Write-Host "Windows firewall remains enabled."

        Write-Host "`nTo stop:"
        Write-Host ".\lan_testing.ps1 stop"

    } catch {

        Write-Warning $_.Exception.Message

        try {

            Remove-LanFirewallRule

            Stop-ManagedSession $State

        } catch {

            Write-Warning (
                "Cleanup requires attention: " +
                $_.Exception.Message
            )
        }

        throw

    } finally {

        foreach ($Name in $Variables) {

            [Environment]::SetEnvironmentVariable(
                $Name,
                $PreviousEnvironment[$Name],
                "Process"
            )
        }
    }
}

# =====================================================
# EXECUTE REQUESTED ACTION
# =====================================================

switch ($Action) {

    "start" {
        Start-LanTesting
    }

    "stop" {
        Stop-LanTesting
        Show-Status
    }

    "status" {
        Show-Status
    }
}

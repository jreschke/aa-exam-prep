<#
.SYNOPSIS
    Converts Microsoft PowerPoint presentations (PPT/PPTX) to PDF files.

.DESCRIPTION
    This script uses Microsoft PowerPoint's COM automation to convert
    PowerPoint files to PDFs with full fidelity (charts, images, fonts, etc.).
    It can process a single file or batch-convert all presentations in a folder.

.PARAMETER Path
    Path to a single PowerPoint file or a directory containing PowerPoint files.

.PARAMETER Recurse
    If specified along with a directory path, converts PPT/PPTX files in all
    subdirectories as well.

.PARAMETER Force
    Overwrites existing PDF files without prompting.

.EXAMPLE
    .\Convert-PptToPdf.ps1 -Path "C:\presentation.pptx"

    Converts a single PowerPoint file to PDF in the same folder.

.EXAMPLE
    .\Convert-PptToPdf.ps1 -Path "C:\MyPresentations"

    Converts all PPT/PPTX files in C:\MyPresentations to PDFs.

.EXAMPLE
    .\Convert-PptToPdf.ps1 -Path "C:\MyPresentations" -Recurse

    Converts all PPT/PPTX files in C:\MyPresentations and all subfolders.

.EXAMPLE
    .\Convert-PptToPdf.ps1 -Path "C:\MyPresentations" -Recurse -Force

    Same as above, but overwrites any existing PDFs without asking.
#>

param(
    [Parameter(Mandatory = $true, Position = 0, HelpMessage = "Path to a PowerPoint file or folder")]
    [ValidateNotNullOrEmpty()]
    [string]$Path,

    [Parameter(HelpMessage = "Recursively search subdirectories for PowerPoint files")]
    [switch]$Recurse,

    [Parameter(HelpMessage = "Overwrite existing PDF files without prompting")]
    [switch]$Force
)

function Get-PowerPointFiles {
    param(
        [string]$TargetPath,
        [bool]$SearchRecurse
    )

    $files = @()

    if (Test-Path -Path $TargetPath -PathType Container) {
        # It's a directory -- find all PPT/PPTX files
        $searchOption = if ($SearchRecurse) { [System.IO.SearchOption]::AllDirectories } else { [System.IO.SearchOption]::TopDirectoryOnly }
        $files = [System.IO.Directory]::GetFiles($TargetPath, "*.ppt*", $searchOption) | Where-Object {
            $filename = [System.IO.Path]::GetFileName($_)
            $ext = [System.IO.Path]::GetExtension($_).ToLowerInvariant()
            # Skip temporary lock files (starting with ~$)
            ($ext -eq ".ppt" -or $ext -eq ".pptx" -or $ext -eq ".pptm") -and
            (-not $filename.StartsWith("~$"))
        }
    }
    elseif (Test-Path -Path $TargetPath -PathType Leaf) {
        # It's a single file -- check if it's a PowerPoint file
        $filename = [System.IO.Path]::GetFileName($TargetPath)
        $ext = [System.IO.Path]::GetExtension($TargetPath).ToLowerInvariant()
        if (($ext -eq ".ppt" -or $ext -eq ".pptx" -or $ext -eq ".pptm") -and (-not $filename.StartsWith("~$"))) {
            $files = @($TargetPath)
        }
        else {
            Write-Error "The specified file is not a PowerPoint file (.ppt, .pptx, or .pptm): $TargetPath"
            return $null
        }
    }
    else {
        Write-Error "Path not found: $TargetPath"
        return $null
    }

    if ($files.Count -eq 0) {
        Write-Warning "No PowerPoint files found in: $TargetPath"
        return $null
    }

    return $files
}

function Convert-SinglePresentation {
    param(
        [string]$InputFile,
        [Microsoft.Office.Interop.PowerPoint.Application]$PowerPointApp,
        [bool]$OverwriteExisting
    )

    $resolvedPath = Resolve-Path -LiteralPath $InputFile -ErrorAction Stop
    $inputDir = [System.IO.Path]::GetDirectoryName($resolvedPath)
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension($resolvedPath)
    $outputPdf = Join-Path -Path $inputDir -ChildPath "$baseName.pdf"

    # Check if PDF already exists — skip by default, use -Force to overwrite
    if (Test-Path -Path $outputPdf) {
        if (-not $OverwriteExisting) {
            Write-Host "Skipping '$baseName' -- PDF already exists. Use -Force to overwrite." -ForegroundColor Gray
            return $false
        }
        Write-Host "Overwriting existing PDF: $outputPdf" -ForegroundColor Yellow
    }

    $presentation = $null
    try {
        Write-Host "Converting: $InputFile" -ForegroundColor Cyan
        $presentation = $PowerPointApp.Presentations.Open($resolvedPath, $true, $false, $false)
        # ppSaveAsPDF = 32
        $presentation.SaveAs($outputPdf, 32)
        Write-Host "  -> Created: $outputPdf" -ForegroundColor Green
        return $true
    }
    catch {
        Write-Error "Failed to convert '$InputFile': $_"
        return $false
    }
    finally {
        if ($null -ne $presentation) {
            try {
                $presentation.Close()
            }
            catch {
                # Silently ignore close errors
            }
        }
    }
}

# ---- Main Script ----

$files = Get-PowerPointFiles -TargetPath $Path -SearchRecurse $Recurse.IsPresent
if ($null -eq $files) {
    exit 1
}

$powerPointApp = $null
try {
    Write-Host "Starting PowerPoint (window will appear briefly)..." -ForegroundColor Yellow
    $powerPointApp = New-Object -ComObject "PowerPoint.Application"
    $powerPointApp.Visible = [Microsoft.Office.Core.MsoTriState]::msoTrue
    $powerPointApp.DisplayAlerts = [Microsoft.Office.Interop.PowerPoint.PpAlertLevel]::ppAlertsNone

    $successCount = 0
    $failCount = 0

    foreach ($file in $files) {
        if ([string]::IsNullOrWhiteSpace($file)) {
            Write-Warning "Skipping empty/null file path."
            $failCount++
            continue
        }
        try {
            $result = Convert-SinglePresentation -InputFile $file -PowerPointApp $powerPointApp -OverwriteExisting $Force.IsPresent
            if ($result) { $successCount++ } else { $failCount++ }
        }
        catch {
            Write-Error "Error processing file '$file': $_"
            $failCount++
            # PowerPoint may be in a bad state after an error; restart it
            try {
                $powerPointApp.Quit()
            } catch {}
            try {
                $powerPointApp = New-Object -ComObject "PowerPoint.Application"
                $powerPointApp.Visible = [Microsoft.Office.Core.MsoTriState]::msoTrue
                $powerPointApp.DisplayAlerts = [Microsoft.Office.Interop.PowerPoint.PpAlertLevel]::ppAlertsNone
            }
            catch {
                Write-Error "Failed to restart PowerPoint. Aborting."
                exit 1
            }
        }
    }

    # Summary
    $total = $successCount + $failCount
    Write-Host "`n=== Conversion Summary ===" -ForegroundColor Yellow
    Write-Host "Total files processed: $total" -ForegroundColor White
    Write-Host "Successfully converted: $successCount" -ForegroundColor Green
    if ($failCount -gt 0) {
        Write-Host "Failed: $failCount" -ForegroundColor Red
    }
}
catch {
    $errMsg = $_.Exception.Message
    Write-Error "An unexpected error occurred: $errMsg"
    exit 1
}
finally {
    if ($null -ne $powerPointApp) {
        try {
            $powerPointApp.Quit()
        }
        catch {
            # Silently ignore quit errors
        }
    }

    # Force cleanup of COM to prevent lingering PowerPoint processes
    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
}
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$dir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$logo = Join-Path $dir 'logo.png'
$flag = Join-Path $env:TEMP 'mediahub_install.flag'
New-Item -ItemType File -Path $flag -Force | Out-Null
$f = New-Object System.Windows.Forms.Form
$f.Text = 'Installation de MediaHub'
$f.StartPosition = 'CenterScreen'
$f.FormBorderStyle = 'FixedSingle'
$f.MaximizeBox = $false; $f.MinimizeBox = $false
$f.BackColor = [System.Drawing.Color]::FromArgb(8,12,22)
$f.ForeColor = [System.Drawing.Color]::White
$f.ClientSize = New-Object System.Drawing.Size(560,660)
$f.TopMost = $true
if (Test-Path $logo) {
  $pb = New-Object System.Windows.Forms.PictureBox
  $pb.Image = [System.Drawing.Image]::FromFile($logo)
  $pb.SizeMode = 'Zoom'
  $pb.SetBounds(20,20,520,520)
  $f.Controls.Add($pb)
}
$lb = New-Object System.Windows.Forms.Label
$lb.Text = "Installation en cours..." + [Environment]::NewLine + "Merci de patienter."
$lb.SetBounds(20,555,520,50); $lb.TextAlign = 'MiddleCenter'
$lb.Font = New-Object System.Drawing.Font('Segoe UI',10)
$f.Controls.Add($lb)
$pg = New-Object System.Windows.Forms.ProgressBar
$pg.Style = 'Marquee'; $pg.MarqueeAnimationSpeed = 30
$pg.SetBounds(20,610,520,18)
$f.Controls.Add($pg)
$debut = Get-Date
$t = New-Object System.Windows.Forms.Timer
$t.Interval = 700
$t.Add_Tick({ if ((-not (Test-Path $flag)) -or ((Get-Date) - $debut).TotalMinutes -gt 25) { $t.Stop(); $f.Close() } })
$t.Start()
[void]$f.ShowDialog()

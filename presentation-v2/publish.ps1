# Publishes the deck to GitHub Pages.
#
# Builds a clean copy of the deck (index.html + assets only, speaker notes removed, not indexed by search engines)
# and force-pushes it to the `gh-pages` branch. Nothing else from the repository is published.
#
# Run from anywhere:   powershell -ExecutionPolicy Bypass -File presentation-v2\publish.ps1
# Build only (no push): add -NoPush

param([switch]$NoPush)

$ErrorActionPreference = "Stop"
$deck = $PSScriptRoot
$repo = (git -C $deck rev-parse --show-toplevel).Trim()
$remote = (git -C $repo remote get-url origin).Trim()
$site = Join-Path ([System.IO.Path]::GetTempPath()) ("predictax-pages-" + [guid]::NewGuid().ToString("N").Substring(0, 8))

New-Item -ItemType Directory -Path $site | Out-Null
Copy-Item (Join-Path $deck "assets") (Join-Path $site "assets") -Recurse

# index.html: blank out the speaker notes and ask search engines not to index the page
$html = Get-Content (Join-Path $deck "index.html") -Raw -Encoding UTF8
$html = [regex]::Replace($html, '<aside class="notes">.*?</aside>', '<aside class="notes"></aside>', 'Singleline')
$html = $html.Replace('<meta name="viewport" content="width=device-width, initial-scale=1">',
                      "<meta name=`"viewport`" content=`"width=device-width, initial-scale=1`">`n<meta name=`"robots`" content=`"noindex`">")
[System.IO.File]::WriteAllText((Join-Path $site "index.html"), $html, (New-Object System.Text.UTF8Encoding($false)))
New-Item -ItemType File -Path (Join-Path $site ".nojekyll") | Out-Null

Write-Host "Built site in $site"
if ($NoPush) { return }

$name = (git -C $repo config user.name).Trim()
$email = (git -C $repo config user.email).Trim()
git -C $site init -q -b gh-pages
git -C $site config user.name $name
git -C $site config user.email $email
git -C $site add -A
git -C $site commit -q -m "Publish PredictaX townhall presentation (speaker notes removed)"
git -C $site remote add origin $remote
git -C $site push --force origin gh-pages

$m = [regex]::Match($remote, 'github\.com[:/]([^/]+)/([^/.]+)')
Write-Host ""
Write-Host "Pushed. In the repo: Settings > Pages > Source: 'Deploy from a branch', branch gh-pages, folder / (root)."
Write-Host ("Link: https://{0}.github.io/{1}/" -f $m.Groups[1].Value.ToLower(), $m.Groups[2].Value)

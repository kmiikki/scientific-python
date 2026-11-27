# Scientific Reporting and Document Generation

The Unreleased Science configuration for Ubuntu 24.04 LTS, Ubuntu 26.04 LTS and Windows 11 x86-64 has 45 direct conda-forge requests. ReportLab creates PDFs with tables, text, bookmarks and page furniture. pypdf extracts text and merges documents. Jinja2 renders HTML templates. Matplotlib exports vector PDF charts. Plotly can include its JavaScript and data in one HTML file.

Fresh installations receive all three reporting requests. For a previously configured installation, run **1 — Install/update Scientific Python** and review the missing requests. Entering `y` appends them to the current configuration. The package transaction has a separate approval. Existing constraints, channels and optional selections remain authoritative. A transitive Jinja2 installation is still offered as a direct request. See [configuration](configuration.md).

## Generate reports

Run this example with the Science Python in a writable directory. It creates four files using synthetic data. Once the packages are installed, the example works offline and without a desktop, browser, QtWebEngine, keyring, Office or LaTeX.

```python
from pathlib import Path

from jinja2 import Environment
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from plotly import graph_objects as go
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

x, y = [1, 2, 3], [17, 20, 18]
figure = Figure(figsize=(5, 3))
FigureCanvasAgg(figure)
axes = figure.subplots()
axes.plot(x, y, marker="o")
axes.set(xlabel="Sample", ylabel="Temperature (°C)")
figure.savefig("chart.pdf")

report = canvas.Canvas("summary.pdf", pagesize=A4)
report.setTitle("Temperature report")
report.drawString(48, 780, "Temperature measurements in Åbo")
report.save()
with PdfWriter() as merged:
    merged.append("summary.pdf")
    merged.append("chart.pdf")
    merged.write("report.pdf")
print(PdfReader("report.pdf").pages[0].extract_text())

chart = go.Figure(go.Scatter(x=x, y=y))
template = Environment(autoescape=True).from_string(
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<title>{{ title }}</title></head><body><h1>{{ title }}</h1>'
    '{{ chart | safe }}</body></html>'
)
html = template.render(title="Temperatures in Åbo",
                       chart=chart.to_html(full_html=False, include_plotlyjs=True))
Path("report.html").write_text(html, encoding="utf-8")
```

Mark only trusted, program-generated chart markup as safe. Each standalone HTML file includes the Plotly.js bundle and takes several megabytes. External maps, fonts or linked data can still require connectivity. Interacting with a chart requires a JavaScript-capable browser. Text extraction requires text in the PDF. Scanned pages need separate OCR. [Plotly HTML export options](https://plotly.com/python-api-reference/generated/plotly.io.to_html.html)

## Functional verification

The [shared check](../shared/science_reporting.py) generates and reads back a multipage A4 report, repeats a 96-row table heading, verifies the title, Executive Summary, paragraphs, all six Nordic letters, headers and page numbers, and checks bookmark destinations. It compares the embedded Matplotlib image to the generated chart, verifies vector drawing operations in the standalone PDF, then merges and checks the documents with pypdf. The Jinja2 check parses the saved HTML and verifies the inline Plotly.js bundle, chart container and serialized measurement values. Browser interaction is **NOT TESTED** by this check.

The script prints JSON with a status and versions for each format and exits nonzero on failure. Reports and the Matplotlib cache are removed on exit. Use `--checks pdf` or `--checks html` for a single format. Install/update also records `checks.reporting` in `science-runtime.json`. With customized requests, PDF needs ReportLab, pypdf and Matplotlib, and HTML needs Jinja2 and Plotly. A format with omitted requests is marked `SKIP` with the missing names. Import checks still cover each requested reporting package.

## Unreleased verification results

The preparation run used Micromamba 2.10.0 and conda-forge on 26–27 November 2026. The two installer version fields still identify the v0.9.2 base. The next release version is unassigned.

| Configuration or check | Result | Observed scope |
|---|---|---|
| Ubuntu 24.04 LTS x86-64 | **PASS** | Fresh 45-request solve and a disposable environment containing all 583 exact package identities. Ordinary CPython 3.14.10, Spyder 6.1.8, OpenCV 5.1.0 Qt6, Qt 6.12.0 and FFmpeg 9.1.0 GPL. |
| Ubuntu 26.04 LTS x86-64 | **PASS** solver, **NOT TESTED** native execution | The glibc 2.43 target selected the same 583 archives as the Ubuntu 24.04 glibc 2.39 target. [Ubuntu 26.04 libc6](https://packages.ubuntu.com/en/resolute/amd64/libc6) |
| Windows 11 x64 | **PASS** cross-platform planning | The actual PowerShell default list matched the `win-64` solve. Fresh installation selected 492 records. A simulated update from the 487-record, 42-request baseline added five archives and retained every existing identity. Both plans passed the Windows media, ABI, package and transaction-lock checks. |
| Niobium existing environment | **PASS** update planning | Micromamba ran the installer's `update --all` dry run on copied metadata with the saved CUDA PyTorch request and detected GPU limits. The plan retained Python 3.14.10, Spyder 6.1.8, OpenCV 5.0.0 Qt6, FFmpeg 9.0.2 GPL and PyTorch 2.13.0 CUDA. |
| Functional reporting on Ubuntu 24.04 | **PASS** | In a network-isolated, headless process, pypdf read back a four-page A4 report and a five-page merged PDF. The offline HTML contained the complete Plotly.js bundle and all four measurements. The documented example ran. The checks rejected a truncated PDF, an external script and a changed measurement. Temporary reports and caches were removed. |
| Linux runtime and diagnostics | **PASS** | Interpreter and executable identity, effective imports, package metadata, `pip check`, Qt6/OpenCV build, FFmpeg capabilities, synthetic video round-trip and the collected reporting result. |
| Windows installer logic on Linux | **PASS** | PowerShell 7.4.6 parsed 38 scripts. Thirteen PowerShell suites passed, including 73 configuration cases and 24 transaction cases. The Windows runtime checker also exercised the shared PDF/HTML probe using the isolated Linux Python. |
| Source and distribution regressions | **PASS** | 135 Python tests, including package approval, customized configurations, two extracted installer ZIPs and integrity checks. Both platform manifests and the source SHA-256 manifest matched. |
| Maintainer's end-to-end Niobium update and functional acceptance | **PASS** | On 27 November 2026, the maintainer confirmed that the update completed successfully and accepted the PDF and HTML test results. |
| Physical Windows 11 installer, Windows PowerShell 5.1, native runtime and desktop | **NOT TESTED** | Required before release. Includes reporting imports, actual PDF/HTML generation, first Spyder console and relevant platform regressions. |
| Browser interaction and native Ubuntu 26.04 desktop | **NOT TESTED** | HTML verification covers document structure and serialized data. |

### Package resolution

The three reporting requirements have no new version pins. All three target solves selected **ReportLab 5.1.2**, **pypdf 7.2.0** and **Jinja2 3.1.6**, with Matplotlib 3.11.2 and Plotly 7.2.0. Compared with the previous 42 requests solved against the same channel metadata, Linux and Windows each added ReportLab, pypdf and three transitive packages, **freetype-py 2.3.0**, **pycairo 1.29.2** and **rlpycairo 0.4.0**. Jinja2 already existed in both baselines. Every previously selected version, build and SHA-256 was identical in those comparisons.

At the time of the dry runs, Niobium had 613 installed Conda records that predated the channel snapshot. Its full update plan proposed 53 LINK and 47 UNLINK events for a total of 619 records. Repeating the same update with the old requirements proposed the same 47 replacements and the same additional `tcm 1.6.0`. The reporting delta was the five packages above. These counts describe the pre-update dry runs.

<details>
<summary>Existing package changes proposed by both Niobium update plans</summary>

| Package | Installed version | Planned version |
|---|---|---|
| `argon2-cffi-bindings` | 26.1.0 | 26.2.0 |
| `aws-c-common` | 1.0.5 | 1.0.6 |
| `bleach`, `bleach-with-css` | 6.3.0 | 6.4.0 |
| `ca-certificates`, `certifi` | 2026.10.23 | 2026.11.20 |
| `cftime` | 1.6.5 | 1.6.6 |
| `charset-normalizer` | 3.5.2 | 3.5.3 |
| `cloudpickle` | 3.1.2 | 3.1.3 |
| `decorator` | 5.3.1 | 5.3.2 |
| `filelock` | 4.2.12 | 4.3.1 |
| `hypothesis` | 6.170.15 | 6.170.17 |
| `ipython` | 9.18.1 | 9.19.1 |
| `libdav1d7` | 1.5.4 | 1.5.5 |
| `libexpat` | 2.9.0 | 2.11.0 |
| `mkl` | 2026.1.0 | 2026.2.1 |
| `nccl` | 2.32.6.1 | 2.32.7.1 |
| `openexr` | 3.5.4 | 3.5.5 |
| `packaging` | 26.3 | 26.4 |
| `platformdirs` | 4.14.7 | 4.14.8 |
| `plotly` | 7.1.0 | 7.2.0 |
| `pyqt5-sip` | 12.17.0 | 12.19.0 |
| `rdma-core` | 65.0 | 66.0 |
| `soupsieve` | 4.1.2 | 4.1.3 |
| `tbb` | 2023.1.0 | 2023.2.0 |
| `tinycss2` | 1.5.1 | 1.4.0 |
| `watchdog` | 7.1.0 | 7.1.1 |
| `wcwidth` | 0.9.4 | 0.9.5 |
| `yaml` | 0.2.5 | 0.2.7 |

The 18 same-version build replacements were `fonttools`, `gflags`, `glib`, `glib-tools`, `gmpy2`, `libavif16`, `libcrc32c`, `libglib`, `netcdf4`, `prometheus-cpp`, `pynacl`, `pyqt`, `pyside6`, `pyyaml`, `pyzmq`, `rav1e`, `sleef`, `tornado`.

</details>

## Maintainer acceptance

### Niobium

1. Close Science applications and kernels. In a desktop terminal, open the checkout and start the staged installer as the normal user.

   ```bash
   cd ~/projects/scientific-python-env
   bash linux/00-menu.sh
   ```

2. Choose **1 — Install/update Scientific Python** and then **3 — Existing**. Confirm that the executable is `~/.local/bin/micromamba` and the root is `~/.local/share/mamba`. Review the three missing requests and approve them. Keep the existing CUDA PyTorch choice.
3. Review the package plan with `full` and approve the intended transaction. Let all nine installer steps finish. Check for `Installation status: SUCCESS` and inspect the runtime and diagnostics results. Start the managed Spyder launcher, open its first IPython console and verify the existing CUDA selection. Run the standalone check from the same checkout.

   ```bash
   ~/.local/share/mamba/envs/science/bin/python -IB -c 'import sys; print(sys.version); assert sys.version_info[:2] == (3, 14)'
   ~/.local/share/mamba/envs/science/bin/python -IB shared/science_reporting.py
   ```

4. Record the installer result, package versions, both reporting PASS results and relevant regression results. Resolve any failure and repeat the affected checks. Successful functional acceptance and explicit maintainer authorization are required before committing and pushing to `main`.

### Physical Windows 11

1. After the authorized push, use the verified GitHub `main` revision. Keep `windows/` and `shared/` together. Start `windows\00-START-HERE.cmd` and select **1 — Install/update Scientific Python**. Complete the installer and its approvals in the selected Home or Safe layout.
2. In Windows PowerShell 5.1, from the repository root, use the exact Science prefix shown by the installer. For Home the following commands select it. For Safe, replace the first assignment with the displayed `envs\science` path.

   ```powershell
   $prefix = Join-Path $env:USERPROFILE 'micromamba\envs\science'
   . .\windows\science-launcher-common.ps1
   $env:Path = Get-ScienceSpyderPath -OriginalPath $env:Path -Science $prefix
   $python = Join-Path $prefix 'python.exe'
   & $python -IB -c "import sys, reportlab, pypdf, jinja2; print(sys.version); assert sys.version_info[:2] == (3, 14)"
   if ($LASTEXITCODE) { throw 'Python or reporting imports failed' }
   & $python -IB .\shared\science_reporting.py
   if ($LASTEXITCODE) { throw 'Reporting content check failed' }
   ```

3. Confirm both PDF and HTML results, run menu **D** and inspect `runtime.json`. Verify the managed Spyder launcher and first console, Qt6/OpenCV, FFmpeg/FFV1, OpenCL and the selected packages. Capture the OS, PowerShell and Python versions, exact source revision and results. From the source checkout, `tests\verify_windows_powershell51.ps1` runs the native PowerShell fixture regressions. The [Windows regression guide](testing.md#windows-11-native-acceptance-pending) describes the existing platform checks.
4. Record physical acceptance before finalizing release notes or authorizing a tag and GitHub Release. Correct any failure and repeat affected checks. The [release checklist](release-checklist.md) describes the authorization and artifact verification steps.

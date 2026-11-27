"""Create and verify offline scientific reports using the current Science Python."""
import argparse
from html.parser import HTMLParser
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import sys
import tempfile

TITLE = 'Scientific Reporting'
SUMMARY = 'Executive Summary'
MEASUREMENTS = 'Measurements'
PARAGRAPH = 'This report summarizes a synthetic temperature series.'
UNICODE = 'Hämeenlinna, Örebro, Åbo, blåbär, Ähtäri, lämpötila: ä ö å Ä Ö Å'
HEADER = 'Scientific Python reporting check'
CHART_TITLE = 'Sample temperatures'
X = [1, 2, 3, 4]
Y = [16, 20, 18, 22]
STATIONS = ('Hämeenlinna', 'Åbo', 'Örebro')
ROWS = 96


class ReportCheckError(ValueError):
    """A content check failed. Messages describe only the synthetic report."""


def require(condition, description):
    if not condition:
        raise ReportCheckError(description)


def make_charts(root):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6, 2.6), layout='constrained')
    FigureCanvasAgg(figure)
    axes = figure.subplots()
    axes.plot(X, Y, marker='o')
    axes.set(title=CHART_TITLE, xlabel='Sample', ylabel='Temperature (°C)')
    figure.savefig(root / 'chart.png', dpi=120)
    figure.savefig(root / 'chart.pdf')


def make_pdf(root):
    from matplotlib import get_data_path
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer

    class Report(SimpleDocTemplate):
        def afterFlowable(self, flowable):
            if isinstance(flowable, Paragraph) and flowable.style.name == 'Heading1':
                heading = flowable.getPlainText()
                self.canv.bookmarkPage(heading)
                self.canv.addOutlineEntry(heading, heading)

    def page_details(canvas, document):
        canvas.saveState()
        canvas.setFont('DejaVuSans', 9)
        canvas.drawString(48, A4[1] - 33, HEADER)
        canvas.drawRightString(A4[0] - 48, 31, f'Page {document.page}')
        canvas.restoreState()

    fonts = Path(get_data_path()) / 'fonts/ttf'
    for name in ('DejaVuSans', 'DejaVuSans-Bold'):
        pdfmetrics.registerFont(TTFont(name, str(fonts / (name + '.ttf'))))
    styles = getSampleStyleSheet()
    for name in ('Normal', 'Title', 'Heading1'):
        styles[name].fontName = 'DejaVuSans' if name == 'Normal' else 'DejaVuSans-Bold'

    rows = [['Sample ID', 'Station', 'Temperature (°C)']]
    for i in range(ROWS):
        rows.append([f'Sample {i + 1:03}', STATIONS[i % len(STATIONS)], f'{16 + (i % 13) / 2:.1f}'])
    table = LongTable(rows, colWidths=[100, 200, 170], repeatRows=1, style=[
        ('FONTNAME', (0, 0), (-1, -1), 'DejaVuSans'),
        ('FONTNAME', (0, 0), (-1, 0), 'DejaVuSans-Bold'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ])
    report = Report(str(root / 'report.pdf'), pagesize=A4, title=TITLE,
                    leftMargin=48, rightMargin=48, topMargin=53, bottomMargin=51)
    report.build([
        Paragraph(TITLE, styles['Title']), Paragraph(SUMMARY, styles['Heading1']),
        Paragraph(PARAGRAPH, styles['Normal']), Paragraph(UNICODE, styles['Normal']),
        Image(str(root / 'chart.png'), width=432, height=187.2), Spacer(1, 12),
        Paragraph(MEASUREMENTS, styles['Heading1']), table,
    ], onFirstPage=page_details, onLaterPages=page_details)


def verify_pdf(root):
    from io import BytesIO
    from PIL import Image
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.pagesizes import A4

    def read(name):
        return PdfReader(BytesIO((root / name).read_bytes()))

    def text_lines(page):
        return [line.strip() for line in page.extract_text().splitlines() if line.strip()]

    report = read('report.pdf')
    pages = [text_lines(page) for page in report.pages]
    require(len(pages) > 1 and report.metadata.title == TITLE, 'Multipage report title')
    require(all(item in pages[0] for item in (TITLE, SUMMARY, PARAGRAPH, UNICODE)), 'Report text and Unicode')
    with Image.open(root / 'chart.png') as chart_image:
        pixels = chart_image.convert('RGB').tobytes()
        require(any(image.image.size == chart_image.size and image.image.convert('RGB').tobytes() == pixels
                    for image in report.pages[0].images), 'Embedded chart image')
    # PDF text extractors can separate adjacent cells with spaces or newlines.
    table_pages = [' '.join(' '.join(lines).split()) for lines in pages]
    table_pages = [page for page in table_pages if re.search(r'\bSample \d{3}\b', page)]
    header = 'Sample ID Station Temperature (°C)'
    require(len(table_pages) > 1 and all(header in page for page in table_pages), 'Repeated table headings')
    rows = re.findall(r'\bSample (\d{3}) (\S+) (\d+\.\d+)\b', ' '.join(table_pages))
    expected = [(f'{i + 1:03}', STATIONS[i % len(STATIONS)], f'{16 + (i % 13) / 2:.1f}') for i in range(ROWS)]
    require(rows == expected, 'Complete ordered table with station names and temperatures')
    for number, (page, lines) in enumerate(zip(report.pages, pages), 1):
        size = page.mediabox.width, page.mediabox.height
        require(all(abs(float(actual) - expected) < 0.01 for actual, expected in zip(size, A4)), 'A4 page size')
        require(HEADER in lines and f'Page {number}' in lines, 'Page header and number')

    def verify_bookmarks(reader):
        require([entry.title for entry in reader.outline] == [SUMMARY, MEASUREMENTS], 'Bookmark titles')
        for entry in reader.outline:
            index = reader.get_destination_page_number(entry)
            require(0 <= index < len(pages) and entry.title in pages[index], 'Bookmark destination')

    verify_bookmarks(report)
    chart = read('chart.pdf')
    require(len(chart.pages) == 1 and CHART_TITLE in chart.pages[0].extract_text(), 'Standalone PDF chart')
    operators = {operator for _, operator in chart.pages[0].get_contents().operations}
    require(not chart.pages[0].images and {b'l', b'S'} <= operators, 'Vector chart paths')
    with PdfWriter() as merged:
        merged.append(report)
        merged.append(chart)
        merged.write(root / 'merged.pdf')
    combined = read('merged.pdf')
    require(len(combined.pages) == len(pages) + 1, 'Merged page count')
    require([text_lines(p) for p in combined.pages[:-1]] == pages, 'Merged report content')
    require(CHART_TITLE in combined.pages[-1].extract_text(), 'Merged chart content')
    verify_bookmarks(combined)
    return {'a4_pages': len(pages), 'merged_pages': len(combined.pages), 'table_rows': ROWS,
            'versions': {n: version(n) for n in ('reportlab', 'pypdf', 'matplotlib')}}


def pdf_report(root):
    make_charts(root)
    make_pdf(root)
    return verify_pdf(root)


class ReportHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tag = None
        self.text = []
        self.scripts = []
        self.chart_divs = 0

    def handle_starttag(self, tag, attrs):
        self.tag = tag
        attributes = dict(attrs)
        require(not {'src', 'href', 'srcset'} & attributes.keys(), 'External HTML resource')
        if tag == 'div' and attributes.get('id') == 'measurements':
            self.chart_divs += 1

    def handle_endtag(self, tag):
        self.tag = None

    def handle_data(self, data):
        if self.tag == 'script':
            self.scripts.append(data)
        elif self.tag in ('title', 'h1', 'h2', 'p'):
            self.text.append((self.tag, data))


def verify_html(html):
    from plotly.offline import get_plotlyjs

    document = ReportHTML()
    document.feed(html)
    document.close()
    require(document.text == [('title', TITLE), ('h1', TITLE), ('h2', SUMMARY), ('p', UNICODE)], 'HTML report text')
    require(document.chart_divs == 1, 'Chart container')
    bundle = get_plotlyjs()
    require(any(bundle in script for script in document.scripts), 'Inline Plotly.js bundle')
    call = re.compile(r'Plotly\.newPlot\(\s*"measurements"\s*,\s*')
    calls = [(script, match.end()) for script in document.scripts for match in call.finditer(script)]
    require(len(calls) == 1, 'Plotly call targets the chart container')
    script, start = calls[0]
    traces, _ = json.JSONDecoder().raw_decode(script[start:])
    require(len(traces) == 1 and traces[0]['type'] == 'scatter'
            and traces[0]['x'] == X and traces[0]['y'] == Y, 'Serialized chart data')


def html_report(root):
    from jinja2 import Environment
    from plotly import graph_objects as go

    chart = go.Figure(go.Scatter(x=X, y=Y, mode='lines+markers'))
    chart.update_layout(title=CHART_TITLE, xaxis_title='Sample', yaxis_title='Temperature (°C)')
    template = Environment(autoescape=True).from_string("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{{ title }}</title></head>
<body><h1>{{ title }}</h1><h2>{{ summary }}</h2><p>{{ text }}</p>{{ chart | safe }}</body></html>""")
    html = template.render(title=TITLE, summary=SUMMARY, text=UNICODE,
                           chart=chart.to_html(full_html=False, include_plotlyjs=True, div_id='measurements'))
    path = root / 'report.html'
    path.write_text(html, encoding='utf-8')
    verify_html(path.read_text(encoding='utf-8'))
    return {'embedded_chart_points': len(X), 'browser_interactivity': 'NOT TESTED',
            'versions': {n: version(n) for n in ('jinja2', 'plotly')}}


def main():
    checks = {'pdf': pdf_report, 'html': html_report}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checks', nargs='+', choices=checks, default=list(checks))
    selected = parser.parse_args().checks
    results = {}
    with tempfile.TemporaryDirectory(prefix='science-reporting-') as temporary:
        root = Path(temporary)
        os.environ.update(MPLCONFIGDIR=str(root / 'matplotlib'), MPLBACKEND='Agg')
        for name in selected:
            try:
                results[name] = {'status': 'PASS', **checks[name](root)}
            except Exception as error:
                reason = str(error) if isinstance(error, ReportCheckError) else type(error).__name__
                results[name] = {'status': 'FAIL', 'reason': reason}
    print(json.dumps(results, indent=2))
    return int(any(item['status'] == 'FAIL' for item in results.values()))


if __name__ == '__main__':
    sys.exit(main())

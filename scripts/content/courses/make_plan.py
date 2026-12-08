"""Calendar plans of the school courses, built from the same files as the courses.

    python scripts/content/courses/make_plan.py [folder for .xlsx and .docx]

Writes docs/informatika/plan-8.md and plan-9.md; with a folder also Excel and Word files (need openpyxl and
python-docx).
"""
import os
import sys

from check_school import load

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
ROMAN = ('', 'I', 'II', 'III', 'IV')
HEADS = ('№', 'Тема урока', 'Тип урока', 'Часы', 'Должен знать', 'Должен уметь', 'Домашнее задание', 'Дата')
GRADES = {'8': 68, '9': 34}


def one_line(text):
    return ' '.join(str(text).split())


def quarters(grade):
    """[(quarter, [(section, [row, ...]), ...])]; a row follows HEADS."""
    result, number = {}, 0
    for _name, module in load(os.path.join(HERE, 'informatika' + grade)):
        section = module['title'].split(' · ')[-1]
        rows = []
        for lesson in module['lessons']:
            number += 1
            plan = lesson['plan']
            rows.append((number, lesson['title'], plan['type'], 1, one_line(plan['know']), one_line(plan['can']),
                         one_line(plan['homework']), ''))
        result.setdefault(module['period'], []).append((section, rows))
    return sorted(result.items())


def title(grade):
    return 'Календарный план по информатике, %s класс (%d часов)' % (grade, GRADES[grade])


def hours(sections):
    return sum(len(rows) for _name, rows in sections)


def write_markdown(grade):
    folder = os.path.join(ROOT, 'docs', 'informatika')
    os.makedirs(folder, exist_ok=True)
    lines = ['# ' + title(grade), '', 'Учебник: И. Н. Цыбуля и др. «Информатика. 7–9 класс», 2019 (CC BY 4.0).']
    for quarter, sections in quarters(grade):
        lines += ['', '## %s четверть (%d часов)' % (ROMAN[quarter], hours(sections))]
        for section, rows in sections:
            lines += ['', '### ' + section, '', '| ' + ' | '.join(HEADS[:-1]) + ' |',
                      '|' + '---|' * (len(HEADS) - 1)]
            lines += ['| ' + ' | '.join(str(v).replace('|', '\\|') for v in row[:-1]) + ' |' for row in rows]
    path = os.path.join(folder, 'plan-%s.md' % grade)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def write_excel(grade, folder):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    book = Workbook()
    sheet = book.active
    sheet.title = '%s класс' % grade
    side = Side(style='thin', color='808080')
    border = Border(left=side, right=side, top=side, bottom=side)
    sheet.append([title(grade)])
    sheet['A1'].font = Font(bold=True, size=14)
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(HEADS))
    sheet.append(list(HEADS))
    marked = [2]
    for quarter, sections in quarters(grade):
        sheet.append(['%s четверть (%d часов)' % (ROMAN[quarter], hours(sections))])
        marked.append(sheet.max_row)
        sheet.merge_cells(start_row=sheet.max_row, start_column=1, end_row=sheet.max_row, end_column=len(HEADS))
        for section, rows in sections:
            sheet.append(['Раздел: ' + section])
            sheet.cell(row=sheet.max_row, column=1).font = Font(italic=True)
            sheet.merge_cells(start_row=sheet.max_row, start_column=1, end_row=sheet.max_row, end_column=len(HEADS))
            for row in rows:
                sheet.append(list(row))
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
            cell.border = border
    for number in marked:
        for cell in sheet[number]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='DDE6F0')
    for letter, width in zip('ABCDEFGH', (5, 38, 15, 6, 30, 30, 44, 11)):
        sheet.column_dimensions[letter].width = width
    sheet.print_title_rows = '2:2'
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = 9
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToHeight = 0
    path = os.path.join(folder, 'kalendarnyi-plan-informatika-%s.xlsx' % grade)
    book.save(path)
    return path


def write_word(grade, folder):
    import docx
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm, Pt, RGBColor
    document = docx.Document()
    page = document.sections[0]
    page.orientation = WD_ORIENT.LANDSCAPE
    page.page_width, page.page_height = Cm(29.7), Cm(21)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Cm(1.2)
    normal = document.styles['Normal']
    normal.font.name, normal.font.size = 'Times New Roman', Pt(11)

    def heading(text):
        paragraph = document.add_paragraph()
        paragraph.alignment = 1
        run = paragraph.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = True, Pt(14), RGBColor(0, 0, 0)

    heading(title(grade))
    widths = (1, 5, 2.4, 1.2, 4.3, 4.3, 7, 1.8)
    table = document.add_table(rows=1, cols=len(HEADS))
    table.style = 'Table Grid'
    for cell, head in zip(table.rows[0].cells, HEADS):
        cell.text = head
        cell.paragraphs[0].runs[0].bold = True

    def full_row(text):
        cells = table.add_row().cells
        merged = cells[0].merge(cells[-1])
        merged.text = text
        merged.paragraphs[0].runs[0].bold = True

    for quarter, sections in quarters(grade):
        full_row('%s четверть (%d часов)' % (ROMAN[quarter], hours(sections)))
        for section, rows in sections:
            full_row('Раздел: ' + section)
            for row in rows:
                for cell, value in zip(table.add_row().cells, row):
                    cell.text = str(value)
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = Cm(width)
    path = os.path.join(folder, 'kalendarnyi-plan-informatika-%s.docx' % grade)
    document.save(path)
    return path


if __name__ == '__main__':
    for grade in GRADES:
        print(write_markdown(grade))
        if len(sys.argv) > 1:
            os.makedirs(sys.argv[1], exist_ok=True)
            print(write_excel(grade, sys.argv[1]))
            print(write_word(grade, sys.argv[1]))

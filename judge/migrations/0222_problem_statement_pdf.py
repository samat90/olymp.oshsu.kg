from django.db import migrations, models

import judge.utils.statement_pdf


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0221_detailed_topics'),
    ]

    operations = [
        migrations.AddField(
            model_name='problem',
            name='statement_pdf',
            field=models.FileField(
                blank=True, help_text='Optional. A PDF file of the statement, up to 10 MB.', null=True,
                storage=judge.utils.statement_pdf.StatementPdfStorage(),
                upload_to=judge.utils.statement_pdf.statement_pdf_name,
                validators=[judge.utils.statement_pdf.validate_pdf], verbose_name='PDF statement'),
        ),
    ]

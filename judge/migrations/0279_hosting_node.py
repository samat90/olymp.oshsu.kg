from django.db import migrations, models

STACKS = [
    ('auto', 'Определить само'), ('react', 'React'), ('django', 'Django'), ('flask', 'Flask'), ('fastapi', 'FastAPI'),
    ('node', 'Node.js'), ('php', 'PHP'), ('static', 'HTML, CSS, JS'), ('docker', 'Dockerfile'),
    ('pocketbase', 'PocketBase'),
]


class Migration(migrations.Migration):

    dependencies = [
        ('judge', '0278_hosting'),
    ]

    operations = [
        migrations.AlterField(
            model_name='hostedproject',
            name='stack',
            field=models.CharField(choices=STACKS, default='auto', max_length=10, verbose_name='Стек'),
        ),
    ]

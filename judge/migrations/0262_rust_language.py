"""Rust: a language of every problem, the compiler and the editors (judge side: scripts/judge/RUST.py)."""
from django.db import migrations

RUST = {
    'name': 'Rust 1.100', 'short_name': 'Rust', 'common_name': 'Rust', 'ace': 'rust', 'pygments': 'rust',
    'extension': 'rs', 'info': '',
    'template': 'use std::io::{self, Read};\n\nfn main() {\n    let mut input = String::new();\n'
                '    io::stdin().read_to_string(&mut input).unwrap();\n'
                '    let v: Vec<i64> = input.split_whitespace().map(|x| x.parse().unwrap()).collect();\n'
                '    println!("{}", v[0] + v[1]);\n}\n',
    'description': 'Rust 1.100, edition 2024, rustc -O. Один файл .rs, только стандартная библиотека.',
}


def forward(apps, schema_editor):
    alias = schema_editor.connection.alias
    Language = apps.get_model('judge', 'Language')
    Problem = apps.get_model('judge', 'Problem')
    links = Problem.allowed_languages.through.objects.using(alias)
    # The stock DMOJ fixture may already have a RUST row (Cargo with crates): it becomes this one.
    language, _ = Language.objects.using(alias).update_or_create(key='RUST', defaults=RUST)
    problem_ids = Problem.objects.using(alias).values_list('pk', flat=True)
    links.bulk_create([links.model(problem_id=pk, language_id=language.pk) for pk in problem_ids],
                      ignore_conflicts=True, batch_size=5000)


class Migration(migrations.Migration):
    dependencies = [('judge', '0261_ai_keys_one_list')]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]

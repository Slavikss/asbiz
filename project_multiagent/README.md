# Кризис поставок, команда 02

Моделируем закупку после задержки S1. Single ведёт весь кейс, Multi делит работу между аналитиком и закупщиком. Оба режима должны покрыть дефицит к сроку по минимальной допустимой цене или передать кейс человеку.

[Отчёт](report/README.md) · [Презентация](docs/slides.pdf) · [Концепция до прогона](docs/concept.md) · [Задание](задание_проект.md) · [Практика 2](../project_company/отчёт_практика_2.md)

## Проверка и просмотр трасс

Команды запускаются из `project_multiagent/` в Python 3.11+.

```bash
python -m pip install -r requirements.txt
python -m pytest tests -v
python -m my_project.run_eval --out runs/my_project --k 2
python tools/verify_project.py --runs runs/my_project --freeze-ref "$(cat report/FREEZE_REF)" --json
```

Это прогон с `FakeLLM`. Для проверки итогового прогона распакуйте комплект защиты в `project_multiagent/` и выполните:

```bash
python tools/verify_project.py --runs runs/final --freeze-ref "$(cat report/FREEZE_REF)" --json
python tools/show_episode.py --runs runs/final --scenario demand_peak --run 1
```

## Повтор итогового прогона

Настройте шлюз курса по [`.env.example`](../.env.example). Клиент использует `deepseek-flash` без локального кэша ответов.

```bash
FREEZE_REF=$(cat report/FREEZE_REF)
git diff --exit-code "$FREEZE_REF" -- framework/ my_project/ tests/ tools/ docs/concept.md CLAUDE.md requirements.txt ../desk/
git ls-files --others --exclude-standard -- framework/ my_project/ tests/ tools/ ../desk/
```

Обе команды Git должны завершиться без вывода. Запустите сравнение в новом каталоге:

```bash
python -m my_project.run_eval --live --out runs/reproduced --k 2
python tools/verify_project.py --runs runs/reproduced --freeze-ref "$FREEZE_REF" --json
```

Если шлюз прервал запуск, повторите всю серию на том же коммите.

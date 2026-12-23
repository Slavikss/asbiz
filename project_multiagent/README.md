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
git worktree add --detach "$(git rev-parse --show-toplevel)-frozen" "$FREEZE_REF"
```

Команда создаёт отдельную папку на версии исходного эксперимента. Запустите в ней из `project_multiagent/` с настроенным окружением:

```bash
FREEZE_REF=$(git rev-parse HEAD)
python -m my_project.run_eval --live --out runs/reproduced --k 2
python tools/verify_project.py --runs runs/reproduced --freeze-ref "$FREEZE_REF" --json
```

Если шлюз прервал запуск, повторите всю серию на том же коммите.

## Интерактивная презентация

После прогона соберите восемь слайдов с пошаговым разбором закупки и сравнением агентов с алгоритмом без LLM.

```bash
python -m demo.build --runs runs/my_project
python -m pytest demo -q
```

Откройте `runs/defense/presentation.html` в браузере. Стрелки переключают слайды, пробел показывает следующий шаг, T открывает парные трассы.
Для серии DeepSeek укажите `--runs runs/reproduced`. HTML содержит данные эпизодов и работает без сети.

На слайде 7 в «Как работает алгоритм» можно открыть дополнительные кейсы и их трассы.

Для дополнительной серии в рабочей версии есть флаг `--extended`. Она включает пять отдельных сценариев, в том числе перенос доставки после резерва. Для VseLLM задайте в `.env` модель `deepseek/deepseek-v4.1-flash-1017` и укажите тот же ID через `--model`. Соберите HTML из `runs/reproduced` и `runs/extended`.

```bash
python -m my_project.run_eval --extended --out runs/extended-rehearsal --k 2
python -m demo.build --runs runs/my_project --extended-runs runs/extended-rehearsal
```

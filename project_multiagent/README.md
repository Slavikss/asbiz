# «Меридиан-Дистрибьюшн» · кризис поставок · финал team_02

Вячеслав Гуч, Семён Колчин, Дмитрий Куценко. Сравниваем одиночного агента и пару «аналитик → закупщик» на задаче закрыть прогнозный дефицит к сроку по минимальной допустимой цене или передать кейс человеку. [Задание](задание_проект.md) · [Концепция до замеров](docs/concept.md) · [Итоговый отчёт](report/README.md) · [Презентация](docs/slides.pdf) · [Предыдущая сдача](../project_company/отчёт_практика_2.md).

## Проверка без модели

Из этого каталога, с Python 3.11+ и отдельным окружением:

```bash
python -m pip install -r requirements.txt
python -m pytest tests -v
python -m my_project.run_eval --out runs/my_project --k 2
python tools/verify_project.py --runs runs/my_project --skip-freeze-check --json
python tools/show_episode.py --runs runs/my_project --scenario demand_peak --run 1
```

В итоговой проверке используйте трассы из комплекта защиты и `report/FREEZE_REF`. `show_episode.py --list` выводит все сохранённые пары. Подставные ответы нужны для автономной разработки.

## Повтор итогового сравнения

Настройте доступ к шлюзу по примеру в корне репозитория. Подключение использует `desk` из соседнего каталога и `LLM_MODEL=deepseek-flash`. Один и тот же клиент обслуживает обе версии с отключённым локальным кэшем ответов.

```bash
FREEZE_REF=$(cat report/FREEZE_REF)
git diff --exit-code "$FREEZE_REF" -- framework/ my_project/ tests/ tools/ docs/concept.md CLAUDE.md requirements.txt ../desk/
git ls-files --others --exclude-standard -- framework/ my_project/ tests/ tools/ ../desk/
```

При чистом сравнении и пустом выводе второй команды запустите серию в новом каталоге:

```bash
python -m my_project.run_eval --live --out runs/reproduced --k 2
python tools/verify_project.py --runs runs/reproduced --freeze-ref "$FREEZE_REF" --json
python tools/show_episode.py --runs runs/reproduced --list
```

При ошибке шлюза команда завершится с ненулевым кодом. Повторите всю серию на том же коммите. Сохранённые в `runs/final` трассы исходной сдачи можно открыть даже без доступа к шлюзу.

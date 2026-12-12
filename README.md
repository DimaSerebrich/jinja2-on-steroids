# Jinja2 on Steroids

Це форк Jinja2 3.1.6. На HTML-звіті зі 100 замовленнями він витратив **на 14,0% менше часу на компіляцію** і **на 39,9% менше часу на рендер** порівняно з оригінальною Jinja2 3.1.6. Обидва пакети працювали на тому самому CPython 3.12.9 з MarkupSafe 3.0.2. Звіт п’ять разів читає поля словника для кожного замовлення й екранує HTML. [Шаблон](benchmarks/orders.html) · [Сирі виміри](benchmarks/upstream-vs-fork.json)

| Операція | Jinja2 3.1.6 | Цей форк | Парна зміна часу та 95% інтервал |
| --- | ---: | ---: | ---: |
| Компіляція звіту з тексту | 584,2 мкс | 502,8 мкс | −14,04% [−14,56%, −13,23%] |
| Рендер готового звіту | 222,2 мкс | 133,3 мкс | −39,93% [−40,37%, −39,49%] |
| Повна збірка 500 малих шаблонів у каталог | 63,5 мс | 60,0 мс | −5,96% [−6,75%, −4,84%] |

Кожен рядок виміряно у 40 парах свіжих процесів із чергуванням порядку. Усі процеси дали однаковий HTML, а повні збірки — однакові 500 Python-модулів. Для шаблонів з іншими даними частка часу на читання зі словників, екранування та компіляцію буде іншою. [Методика й усі серії вимірів](benchmarks/README.md)

## Як встановити

```sh
python -m pip install "git+https://github.com/DimaSerebrich/jinja2-on-steroids.git@codex/jinja2-3.1.6"
```

У клонованому репозиторії можна виконати `python -m pip install .`. Пакет імпортується як `jinja2`.

## Повторна збірка каталогу

```python
from jinja2 import Environment, FileSystemLoader

env = Environment(loader=FileSystemLoader("templates"))
env.compile_templates("build/templates", zip=None, incremental_key="release-1")
```

На 500 малих шаблонах перше створення кешу зайняло **93,7 мс** проти **60,0 мс** для повної збірки тим самим форком. Повтор без змін зайняв **29,8 мс** проти **52,2 мс**. Після правки одного шаблону — **30,0 мс** проти **51,8 мс**. Обидві повторні збірки зекономили близько **43% часу**. [20 пар вимірів](benchmarks/remaining/incremental.json)

Використовуйте окремий вихідний каталог. Зміни тексту шаблонів визначаються автоматично. Оновлюйте ключ, коли змінюєте користувацькі фільтри, тести, політики або зовнішні дані, що впливають на компіляцію. [Поведінка кешу й відновлення після перерваної збірки](benchmarks/remaining/README.md)

## Що прискорено

- **Рендер.** Вирази на кшталт `order.customer` швидше читають ключі звичайного словника. Атрибути словника, зокрема `items`, зберігають звичний пріоритет. Прості цикли пропускають створення порожнього словника контексту на кожній ітерації.
- **Компіляція.** Лексер швидше обробляє переноси рядків. Парсер і генератор коду менше разів обходять дерево шаблону, а оптимізатор пропускає структурне порівняння вузла із самим собою. [Виміри окремих змін](benchmarks/optimization-candidates.md)
- **Переклади й асинхронні шаблони.** Вилучення 120 повідомлень для Babel без тегів коментарів зайняло приблизно на 26% менше часу. Асинхронний рендер із `groupby` для 1 000 рядків — приблизно на 16% менше. [Виміри та контрольні сценарії](benchmarks/remaining/README.md)

## Jinja

Jinja is a fast, expressive, extensible templating engine. Special
placeholders in the template allow writing code similar to Python
syntax. Then the template is passed data to render the final document.

It includes:

-   Template inheritance and inclusion.
-   Define and import macros within templates.
-   HTML templates can use autoescaping to prevent XSS from untrusted
    user input.
-   A sandboxed environment can safely render untrusted templates.
-   AsyncIO support for generating templates and calling async
    functions.
-   I18N support with Babel.
-   Templates are compiled to optimized Python code just-in-time and
    cached, or can be compiled ahead-of-time.
-   Exceptions point to the correct line in templates to make debugging
    easier.
-   Extensible filters, tests, functions, and even syntax.

Jinja's philosophy is that while application logic belongs in Python if
possible, it shouldn't make the template designer's job difficult by
restricting functionality too much.


## In A Nutshell

```jinja
{% extends "base.html" %}
{% block title %}Members{% endblock %}
{% block content %}
  <ul>
  {% for user in users %}
    <li><a href="{{ user.url }}">{{ user.username }}</a></li>
  {% endfor %}
  </ul>
{% endblock %}
```

## Donate

The Pallets organization develops and supports Jinja and other popular
packages. In order to grow the community of contributors and users, and
allow the maintainers to devote more time to the projects, [please
donate today][].

[please donate today]: https://palletsprojects.com/donate

## Contributing

See our [detailed contributing documentation][contrib] for many ways to
contribute, including reporting issues, requesting features, asking or answering
questions, and making PRs.

[contrib]: https://palletsprojects.com/contributing/

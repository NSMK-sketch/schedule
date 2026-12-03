const fs = require("fs");
const path = require("path");
const {
  Document,
  Packer,
  Paragraph,
  TextRun,
  Header,
  Footer,
  AlignmentType,
  PageNumber,
  BorderStyle,
  PageBreak,
  ShadingType,
  WidthType,
  Table,
  TableRow,
  TableCell,
  VerticalAlign,
  HeightRule,
} = require("docx");

const NAVY = "1B365D";
const GOLD = "C4A35A";
const INK = "1A1A1A";
const MUTED = "5A6570";
const PAPER = "F4F1EA";
const WHITE = "FFFFFF";
const RULE = "C9C1B2";

const PAGE_W = 11906;
const MARGIN = { top: 794, right: 851, bottom: 794, left: 1134 };
const CONTENT_W = PAGE_W - MARGIN.left - MARGIN.right;

const noneBorder = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const noBorders = {
  top: noneBorder,
  bottom: noneBorder,
  left: noneBorder,
  right: noneBorder,
};

function runsFromMarkdown(text, base) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.filter(Boolean).map((part) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return new TextRun({
        text: part.slice(1, -1),
        font: "Consolas",
        size: base.size - 1,
        color: NAVY,
        italics: false,
        bold: false,
      });
    }
    return new TextRun({ text: part, ...base });
  });
}

function p(options) {
  return new Paragraph(options);
}

function empty(twips) {
  return p({ spacing: { after: twips || 0 }, children: [] });
}

function hrule() {
  return p({
    spacing: { before: 80, after: 200 },
    border: {
      bottom: { style: BorderStyle.SINGLE, size: 8, color: GOLD, space: 1 },
    },
    children: [],
  });
}

function thinRule() {
  return p({
    spacing: { before: 60, after: 160 },
    border: {
      bottom: { style: BorderStyle.SINGLE, size: 6, color: RULE, space: 1 },
    },
    children: [],
  });
}

function band(lines, fill, height) {
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: [CONTENT_W],
    rows: [
      new TableRow({
        height: { value: height, rule: HeightRule.ATLEAST },
        children: [
          new TableCell({
            width: { size: CONTENT_W, type: WidthType.DXA },
            shading: { type: ShadingType.CLEAR, fill },
            borders: noBorders,
            verticalAlign: VerticalAlign.CENTER,
            margins: { top: 80, bottom: 80, left: 160, right: 160 },
            children: lines,
          }),
        ],
      }),
    ],
  });
}

function labelBlock(label, color) {
  return p({
    spacing: { before: 200, after: 80 },
    children: [
      new TextRun({
        text: label.toUpperCase(),
        font: "Times New Roman",
        size: 20,
        bold: true,
        color,
          characterSpacing: 60,
      }),
    ],
  });
}

function bodyText(text) {
  return p({
    spacing: { after: 120, line: 276 },
    alignment: AlignmentType.JUSTIFIED,
    children: runsFromMarkdown(text, {
      font: "Times New Roman",
      size: 26,
      color: INK,
    }),
  });
}

const tickets = [
  {
    n: 1,
    theory:
      "Жизненный цикл программного обеспечения: процессы, этапы, артефакты. Стандарт ISO/IEC/IEEE 12207 (актуальная редакция — 2026). Жизненный цикл программного модуля. Роль сборок (`.dll`, `.exe`) и файла проекта `.csproj` в .NET.",
    practice:
      "Разработать функцию на языке C# для вычисления факториала числа `n` рекурсивным методом.",
  },
  {
    n: 2,
    theory:
      "Понятие программного модуля. Критерии связности (cohesion) и сцепления (coupling). Виды связности. Модульность в C#: пространства имён, сборки, модификаторы `internal` / `public`.",
    practice:
      "Реализовать модуль для работы с одномерным массивом (ввод, вывод, поиск максимального элемента). Продемонстрировать обработку исключений (`try-catch`).",
  },
  {
    n: 3,
    theory:
      "Основные принципы структурного программирования: последовательность, ветвление, цикл. Теорема Бёма — Якопини (Böhm–Jacopini, 1966).",
    practice:
      "Написать программу, которая по введённому номеру месяца выводит количество дней в нём (использовать `switch`-выражение C#; для февраля указать 28 дней либо учесть високосный год).",
  },
  {
    n: 4,
    theory:
      "Типы данных в C#: статическая типизация, значимые и ссылочные типы. Приведение типов: явное приведение (`cast`), операторы `as` и `is`, класс `Convert`.",
    practice:
      "Создать класс `Rectangle` с полями длины и ширины, методами вычисления площади и периметра. Продемонстрировать создание объекта.",
  },
  {
    n: 5,
    theory:
      "Понятие алгоритма. Свойства алгоритма (конечность, детерминированность, массовость, дискретность, результативность). Способы описания алгоритмов.",
    practice:
      "Реализовать бинарный поиск в отсортированном массиве целых чисел. Оценить сложность в нотации «O-большое».",
  },
  {
    n: 6,
    theory:
      "Массивы в C#: одномерные (`int[]`), прямоугольные многомерные (`int[,]`) и зубчатые (`int[][]`). Хранение в памяти: в CLR многомерные массивы укладываются в построчном порядке (row-major, ECMA-335); сравнение со столбцовым порядком (column-major).",
    practice:
      "Транспонировать прямоугольную матрицу 3×4. Вывести исходную и результирующую матрицы.",
  },
  {
    n: 7,
    theory:
      "Строковые типы в C#: `string` и `StringBuilder`, представление в памяти, основные операции (конкатенация, `IndexOf`, `Compare`). Иммутабельность строк.",
    practice:
      "Написать функцию, проверяющую, является ли строка палиндромом (без учёта регистра и пробелов).",
  },
  {
    n: 8,
    theory:
      "Процедуры и функции (в C# — методы). Параметры: формальные и фактические. Способы передачи параметров в C#: по значению, по ссылке (`ref`, `out`, `in`).",
    practice:
      "Реализовать рекурсивную функцию для вычисления n-го числа Фибоначчи. Сравнить с итеративной версией по времени выполнения (`Stopwatch`).",
  },
  {
    n: 9,
    theory:
      "Области видимости переменных в C#: локальная, блочная, поля класса. Время жизни переменных (статические, локальные, объекты в управляемой куче).",
    practice:
      "Продемонстрировать замыкание (closure) на примере функции, возвращающей накопитель суммы (через лямбда-выражение и `Func<int, int>`).",
  },
  {
    n: 10,
    theory:
      "Ссылочные и значимые типы. Передача параметров по значению и по ссылке (`ref`, `out`, `in`). Стек и управляемая куча. Динамическое выделение памяти: оператор `new`. Управление памятью в .NET: сборка мусора, `IDisposable` / `using`, финализация. Понятие утечки управляемой памяти (например, подписка на события) и способы её предотвращения.",
    practice:
      "Написать функцию, меняющую местами значения двух переменных без возврата значения — через передачу по ссылке (`ref`).",
  },
  {
    n: 11,
    theory:
      "Модульное программирование: интерфейс и реализация модуля. Экспорт символов; в C# — модификаторы `public` / `internal`, пространства имён `namespace`, сборки, атрибут `InternalsVisibleTo`.",
    practice:
      "Создать модуль `Geometry` (класс или статический класс) с функциями для вычисления площади круга и длины окружности. Использовать его в основной программе.",
  },
  {
    n: 12,
    theory:
      "Обработка ошибок и исключений. Конструкции `try-catch-finally`. Иерархия исключений (`Exception`, `SystemException`, `ArgumentException` и др.).",
    practice:
      "Реализовать ввод числа с клавиатуры с проверкой на корректность: не число — `FormatException`; целочисленное деление на ноль — `DivideByZeroException` (у вещественных типов получается Infinity/NaN, исключение не выбрасывается); выход за диапазон — собственный класс исключения.",
  },
  {
    n: 13,
    theory:
      "Основы ООП: инкапсуляция, наследование, полиморфизм. Абстракция данных.",
    practice:
      "Создать иерархию классов `Shape → Circle, Square`. Переопределить метод `Draw()`. Продемонстрировать полиморфизм.",
  },
  {
    n: 14,
    theory:
      "Конструкторы и финализаторы (`~ИмяКласса`; в C# это не деструкторы языка C++ и вызываются сборщиком мусора недетерминированно). Виды конструкторов: по умолчанию, с параметрами, копирования (пользовательский конструктор `T(T other)`; у типов `record` синтезируется компилятором). Инициализаторы конструктора (`: base(...)`, `: this(...)`).",
    practice:
      "Написать класс `Vector3D` с полями `x`, `y`, `z` и перегрузить операторы `+` (сложение) и `*` (скалярное произведение).",
  },
  {
    n: 15,
    theory:
      "Статические члены класса (поля, методы, свойства). Статические конструкторы. Паттерн «Одиночка» (Singleton).",
    practice:
      "Реализовать класс-счётчик, который автоматически нумерует создаваемые объекты (статическое поле `counter`).",
  },
  {
    n: 16,
    theory:
      "Наследование: базовый и производный классы. Вызов конструктора базового класса (`base(...)`). Принцип подстановки Барбары Лисков (Liskov Substitution Principle).",
    practice:
      "Разработать класс `Employee` (имя, зарплата) и класс `Manager` с дополнительным полем `bonus`, переопределить метод `CalculateSalary()`.",
  },
  {
    n: 17,
    theory:
      "Абстрактные классы и интерфейсы. Отличия от конкретных классов. Множественное наследование интерфейсов в C# (множественное наследование классов не поддерживается).",
    practice:
      "Определить интерфейс `ICalculable` с методами `Add`, `Sub`. Реализовать его в классе `ComplexNumber` (комплексные числа).",
  },
  {
    n: 18,
    theory:
      "Полиморфизм: статический (перегрузка методов, операторов) и динамический (виртуальные методы `virtual` / `override`, `abstract`). Таблица виртуальных методов (MethodTable в CLR).",
    practice:
      "Перегрузить метод `Print` для вывода данных в различных форматах (JSON, XML, простой текст) на выбор.",
  },
  {
    n: 19,
    theory:
      "Коллекции и обобщения (generics). Контейнеры: `List<T>`, `Dictionary<K, V>`, `Queue<T>`, `Stack<T>`. Типобезопасность.",
    practice:
      "Реализовать обобщённый метод `FindMax<T>`, который принимает массив элементов, поддерживающих сравнение (реализующих `IComparable<T>`).",
  },
  {
    n: 20,
    theory:
      "Многопоточность и асинхронность. Потоки (`Thread`), задачи (`Task`), состояния гонки, взаимные блокировки. Примитивы синхронизации (`lock`, `Mutex`, `Interlocked`).",
    practice:
      "Написать программу, запускающую два потока, каждый из которых увеличивает общий счётчик 1000 раз с корректной синхронизацией (`Interlocked.Increment` или `lock`).",
  },
  {
    n: 21,
    theory:
      "Тестирование программных модулей: виды тестирования (модульное, интеграционное, системное). Юнит-тесты (фреймворки xUnit, NUnit, MSTest).",
    practice:
      "Написать юнит-тесты с набором краевых случаев (пустая строка, один символ, смешанный регистр) для функции проверки точного палиндрома (пробелы и регистр учитываются).",
  },
  {
    n: 22,
    theory:
      "Отладка программ: точки останова, пошаговое выполнение, просмотр стека вызовов и переменных. Профилирование (Visual Studio Diagnostic Tools).",
    practice:
      "Найти и исправить три логические ошибки в предоставленном фрагменте кода на C#: цикл с выходом за границы массива (`i <= Length`); присваивание в условии для типа `bool` (`=` вместо `==`); использование поля, оставшегося со значением по умолчанию (0 / `null`), вместо осмысленной инициализации.",
  },
  {
    n: 23,
    theory:
      "Документирование программного кода: комментарии, XML-документация (комментарии `///` с тегами summary, param, returns), автоматическая генерация документации (актуально — DocFX; Sandcastle — исторический инструмент).",
    practice:
      "Дан класс `Rectangle`. Задокументировать его в формате XML-комментариев и получить краткую справку (компиляция с `/doc` или DocFX).",
  },
];

function ticketPage(ticket, isLast) {
  const children = [
    band(
      [
        p({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({
              text: "ПРОГРАММИРОВАНИЕ (C#)",
              font: "Times New Roman",
              size: 22,
              bold: true,
              color: WHITE,
              characterSpacing: 80,
            }),
          ],
        }),
      ],
      NAVY,
      380
    ),
    empty(80),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { before: 160, after: 40 },
      children: [
        new TextRun({
          text: "ЭКЗАМЕНАЦИОННЫЙ БИЛЕТ",
          font: "Times New Roman",
          size: 22,
          bold: true,
          color: MUTED,
          characterSpacing: 80,
        }),
      ],
    }),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { before: 40, after: 40 },
      children: [
        new TextRun({
          text: `№ ${ticket.n}`,
          font: "Times New Roman",
          size: 56,
          bold: true,
          color: NAVY,
        }),
      ],
    }),
    hrule(),
    labelBlock("1.  Теоретический вопрос", NAVY),
    bodyText(ticket.theory),
    thinRule(),
    labelBlock("2.  Практическое задание", NAVY),
    bodyText(ticket.practice),
  ];

  if (!isLast) {
    children.push(p({ children: [new PageBreak()] }));
  }
  return children;
}

function coverChildren() {
  return [
    band(
      [
        p({
          alignment: AlignmentType.CENTER,
          spacing: { after: 40 },
          children: [
            new TextRun({
              text: "КОМПЛЕКТ ЭКЗАМЕНАЦИОННЫХ БИЛЕТОВ",
              font: "Times New Roman",
              size: 22,
              bold: true,
              color: WHITE,
              characterSpacing: 40,
            }),
          ],
        }),
        p({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({
              text: "каждый билет на отдельной странице",
              font: "Times New Roman",
              size: 18,
              italics: true,
              color: GOLD,
            }),
          ],
        }),
      ],
      NAVY,
      720
    ),
    empty(520),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { after: 80 },
      children: [
        new TextRun({
          text: "Дисциплина",
          font: "Times New Roman",
          size: 24,
          color: MUTED,
          italics: true,
        }),
      ],
    }),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { after: 120 },
      border: {
        bottom: { style: BorderStyle.SINGLE, size: 12, color: GOLD, space: 4 },
      },
      children: [
        new TextRun({
          text: "Программирование (C#)",
          font: "Times New Roman",
          size: 52,
          bold: true,
          color: NAVY,
        }),
      ],
    }),
    empty(360),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { after: 80 },
      children: [
        new TextRun({
          text: "23 билета",
          font: "Times New Roman",
          size: 36,
          bold: true,
          color: INK,
        }),
      ],
    }),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { after: 40 },
      children: [
        new TextRun({
          text: "В каждом билете — теоретический вопрос",
          font: "Times New Roman",
          size: 24,
          color: MUTED,
        }),
      ],
    }),
    p({
      alignment: AlignmentType.CENTER,
      spacing: { after: 480 },
      children: [
        new TextRun({
          text: "и практическое задание на языке C#",
          font: "Times New Roman",
          size: 24,
          color: MUTED,
        }),
      ],
    }),
    band(
      [
        p({
          alignment: AlignmentType.CENTER,
          spacing: { after: 60 },
          children: [
            new TextRun({
              text: "Формулировки сверены с ISO/IEC/IEEE 12207:2026, ECMA-335",
              font: "Times New Roman",
              size: 20,
              color: NAVY,
            }),
          ],
        }),
        p({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({
              text: "и актуальной документацией Microsoft по C# / .NET.",
              font: "Times New Roman",
              size: 20,
              italics: true,
              color: MUTED,
            }),
          ],
        }),
      ],
      PAPER,
      640
    ),
  ];
}

const pageProps = {
  page: {
    size: { width: PAGE_W, height: 16838 },
    margin: MARGIN,
  },
};

const ticketHeader = new Header({
  children: [p({ children: [] })],
});

function footerCell(children, align) {
  return new TableCell({
    width: { size: Math.floor(CONTENT_W / 3), type: WidthType.DXA },
    borders: noBorders,
    verticalAlign: VerticalAlign.CENTER,
    children: [
      p({
        alignment: align,
        children,
      }),
    ],
  });
}

const colW = Math.floor(CONTENT_W / 3);

const ticketFooter = new Footer({
  children: [
    p({
      border: {
        top: { style: BorderStyle.SINGLE, size: 8, color: GOLD, space: 8 },
      },
      children: [],
    }),
    new Table({
      width: { size: CONTENT_W, type: WidthType.DXA },
      columnWidths: [colW, colW, colW],
      rows: [
        new TableRow({
          children: [
            footerCell(
              [
                new TextRun({
                  text: "Дата ______________",
                  font: "Times New Roman",
                  size: 18,
                  color: MUTED,
                }),
              ],
              AlignmentType.LEFT
            ),
            footerCell(
              [
                new TextRun({
                  text: "Билет  ",
                  font: "Times New Roman",
                  size: 18,
                  color: MUTED,
                }),
                new TextRun({
                  children: [PageNumber.CURRENT],
                  font: "Times New Roman",
                  size: 18,
                  bold: true,
                  color: NAVY,
                }),
                new TextRun({
                  text: "  из  ",
                  font: "Times New Roman",
                  size: 18,
                  color: MUTED,
                }),
                new TextRun({
                  children: [PageNumber.TOTAL_PAGES_IN_SECTION],
                  font: "Times New Roman",
                  size: 18,
                  color: MUTED,
                }),
              ],
              AlignmentType.CENTER
            ),
            footerCell(
              [
                new TextRun({
                  text: "Подпись ______________",
                  font: "Times New Roman",
                  size: 18,
                  color: MUTED,
                }),
              ],
              AlignmentType.RIGHT
            ),
          ],
        }),
      ],
    }),
  ],
});

const ticketChildren = tickets.flatMap((ticket, i) =>
  ticketPage(ticket, i === tickets.length - 1)
);

const doc = new Document({
  creator: "Экзаменационные билеты",
  title: "Билеты по программированию (C#)",
  description: "23 экзаменационных билета, каждый на отдельной странице",
  styles: {
    default: {
      document: {
        run: { font: "Times New Roman", size: 26 },
      },
    },
  },
  sections: [
    {
      properties: pageProps,
      headers: {
        default: new Header({ children: [p({ children: [] })] }),
      },
      footers: {
        default: new Footer({
          children: [
            band(
              [
                p({
                  alignment: AlignmentType.CENTER,
                  children: [
                    new TextRun({
                      text: "2  0  2  6",
                      font: "Times New Roman",
                      size: 24,
                      bold: true,
                      color: WHITE,
                      characterSpacing: 80,
                    }),
                  ],
                }),
              ],
              NAVY,
              400
            ),
          ],
        }),
      },
      children: coverChildren(),
    },
    {
      properties: {
        ...pageProps,
        page: {
          ...pageProps.page,
          pageNumbers: { start: 1 },
        },
      },
      headers: { default: ticketHeader },
      footers: { default: ticketFooter },
      children: ticketChildren,
    },
  ],
});

const outPath = path.resolve(
  __dirname,
  "..",
  "Билеты_по_программированию_CSharp.docx"
);

Packer.toBuffer(doc).then((buffer) => {
  fs.writeFileSync(outPath, buffer);
  console.log("Wrote", outPath);
});

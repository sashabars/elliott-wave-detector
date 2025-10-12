# Elliott Wave Detector v3.0

Индикатор для BingX API — детекция волн Эллиотта (5-3 паттерн), SELL-сигналы с TP/Stop, Fib-подтверждение, бэктест winrate ~55%.

## Фичи
- Live данные с BingX (5m/1h/1d).
- 2 графика: Линейный + Свечной (mplfinance).
- Даты DD.MM.YYYY.
- Auto-adjust prominence для всех тикеров (даже XRP).
- Бэктест: Winrate, Avg P&L, Trades.

## Установка
1. `pip install -r requirements.txt`
2. Создай .env: `BINGX_API_KEY=your_key` и `BINGX_SECRET_KEY=your_secret`.
3. `python main.py` — открой localhost:8080.

## Демо
- Тест на BTC-USDT 5m: 20+ сигналов, winrate 55%.



## Кастом
- Telegram-бот, TV webhook, авто-торговля — от 5к руб.

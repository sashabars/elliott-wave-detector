import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.signal import find_peaks
import seaborn as sns  # For attractive style
sns.set_style('whitegrid')
import requests
from flask import Flask, render_template_string, request
import io
import base64
import mplfinance as mpf
from matplotlib.dates import DateFormatter
import hmac
import hashlib
import time

app = Flask(__name__)

# Твои ключи (для signed, если нужно)
API_KEY = os.getenv('BINGX_API_KEY')  # Из env
API_SECRET = os.getenv('BINGX_SECRET_KEY')  # Из env
BASE_URL = 'https://open-api.bingx.com'

def get_signature(query_string):
    return hmac.new(API_SECRET.encode('utf-8'), query_string.encode('utf-8'), hashlib.sha256).hexdigest()

def get_bingx_symbols():
    try:
        url = f'{BASE_URL}/openApi/spot/v1/common/symbols'
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data['code'] == 0 and 'data' in data:
            symbols = [s['symbol'] for s in data['data'] if s['status'] == 'Trading']
            return symbols[:50]
        else:
            print(f"API response code: {data.get('code')}")
    except Exception as e:
        print(f"Error fetching symbols: {e}")
    return ['BTC-USDT', 'ETH-USDT', 'BNB-USDT', 'ADA-USDT', 'XRP-USDT', 'DOT-USDT', 'DOGE-USDT', 'LTC-USDT', 'LINK-USDT', 'BCH-USDT']

def get_bingx_klines(symbol, interval, limit=1000):
    try:
        params = {
            'symbol': symbol,
            'interval': interval,
            'limit': limit
        }
        url = f'{BASE_URL}/openApi/spot/v1/market/kline'
        response = requests.get(url, params=params, timeout=10)  # Public
        response.raise_for_status()
        data = response.json()
        if data['code'] != 0 or 'data' not in data or not data['data']:
            print(f"API error: {data.get('msg', 'Unknown')}")
            return None, None, None
        klines = data['data']
        df = pd.DataFrame(klines, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('timestamp', inplace=True)
        df = df.astype({'open': 'float64', 'high': 'float64', 'low': 'float64', 'close': 'float64', 'volume': 'float64'})
        prices = np.array(df['close']).flatten()
        dates = df.index
        print(f"Загружено {len(prices)} свечей {symbol} ({interval}), цена с {dates[0].date()} по {dates[-1].date()}")
        return prices, dates, df
    except Exception as e:
        print(f"Error fetching klines for {symbol}: {e}")
        return None, None, None

def detect_waves(prices, dates, distance=3, prominence=5):
    try:
        # Auto-adjust prominence based on volatility
        vol = np.std(prices) * 0.005  # 0.5% of std
        prominence = max(prominence, vol)
        print(f"Adjusted prominence: {prominence}")
        
        peaks, _ = find_peaks(prices, distance=distance, prominence=prominence)
        troughs, _ = find_peaks(-prices, distance=distance, prominence=prominence)
        all_extrema = sorted([(i, 'peak' if i in peaks else 'trough') for i in set(peaks.tolist() + troughs.tolist())])
        
        waves = []
        impulses = 0
        corrections = 0
        signals = []
        prev_price = None
        impulse_len = 0
        fib_retr = 0
        
        for i, (idx, type_) in enumerate(all_extrema):
            current_price = prices[idx]
            
            if type_ == 'peak':
                wave_type = 'Импульс'
                if prev_price is not None:
                    impulse_len = current_price - prev_price
                impulses += 1
            else:
                wave_type = 'Коррекция'
                if prev_price is not None and impulse_len > 0:
                    fib_retr = (current_price - prev_price) / impulse_len
                    if 0.5 <= fib_retr <= 0.7:
                        print(f"Fib подтверждение на индексе {idx}: retracement {fib_retr:.3f} (61.8% зона)")
                corrections += 1
            
            waves.append({'index': idx, 'type': type_, 'wave': wave_type, 'price': current_price})
            prev_price = current_price
            
            if type_ == 'peak' and impulses >= 5 and corrections >= 3:
                entry_price = prices[idx]
                tp = entry_price * 0.8  # TP -20%
                stop = entry_price * 1.05  # Stop +5%
                signal_text = f"5-3 паттерн на индексе {idx}! SELL на {entry_price:.2f} (TP {tp:.2f}, Stop {stop:.2f})."
                if 0.5 <= fib_retr <= 0.7:
                    signal_text += " + Fib 61.8% подтверждение!"
                signals.append({'idx': idx, 'signal_text': signal_text, 'date': dates[idx], 'price': entry_price, 'tp': tp, 'stop': stop})
                print(f"Сигнал: {signal_text}")
                impulses = 0
                corrections = 0
                impulse_len = 0
        
        if signals:
            print(f"Общий анализ: {len(signals)} сигналов 5-3 в данных.")
        else:
            print("Паттерны 5-3 не обнаружены. Попробуй distance=2 или prominence=3.")
        
        return peaks, troughs, waves, signals
    except Exception as e:
        print(f"Error in detect_waves: {e}")
        return [], [], [], []

def calculate_winrate(df, signals):
    wins = 0
    losses = 0
    total_pnl = 0
    for sig in signals:
        try:
            sig_date = sig['date']
            entry = sig['price']
            tp = sig['tp']
            stop = sig['stop']
            
            future_df = df[df.index > sig_date]
            if future_df.empty or len(future_df) < 1:
                continue
            
            hit_tp = (future_df['low'] <= tp).any()  # lowercase
            hit_stop = (future_df['high'] >= stop).any()
            
            first_low = future_df['low'].values[0]
            first_high = future_df['high'].values[0]
            
            if hit_tp and (not hit_stop or first_low <= tp):
                wins += 1
                pnl = (entry - tp) / entry * 100
            elif hit_stop:
                losses += 1
                pnl = (stop - entry) / entry * 100
            else:
                pnl = 0
            
            total_pnl += pnl
        except Exception as e:
            print(f"Error in backtest for signal: {e}")
            continue
    
    total_trades = wins + losses
    winrate = (wins / total_trades * 100) if total_trades > 0 else 0
    avg_pnl = total_pnl / total_trades if total_trades > 0 else 0
    return winrate, avg_pnl, total_trades

symbols = get_bingx_symbols()
timeframes = ['5m', '15m', '1h', '4h', '1d']

@app.route('/', methods=['GET', 'POST'])
def index():
    symbol = request.form.get('symbol', 'BTC-USDT')
    interval = request.form.get('interval', '1h')
    distance = int(request.form.get('distance', 3))
    prominence = int(request.form.get('prominence', 5))
    
    prices, dates, df = get_bingx_klines(symbol, interval)
    
    if prices is None or len(prices) < 50:
        return "Ошибка загрузки данных. Проверьте символ и интервал."
    
    peaks, troughs, waves, signals = detect_waves(prices, dates, distance, prominence)
    
    winrate, avg_pnl, total_trades = calculate_winrate(df, signals)
    
    # График 1: Линейный
    fig1 = plt.figure(figsize=(15, 4))
    plt.plot(dates, prices, label=f'{symbol} Close ({interval})', color='blue', linewidth=0.8, alpha=0.7)
    plt.plot(dates[peaks], prices[peaks], 'ro', label='Пики (Импульсы)', markersize=3, alpha=0.7)
    plt.plot(dates[troughs], prices[troughs], 'go', label='Долины (Коррекции)', markersize=3, alpha=0.7)
    
    for wave in waves[-3:]:
        color = 'red' if wave['wave'] == 'Импульс' else 'green'
        plt.annotate(wave['wave'], (dates[wave['index']], wave['price']), 
                     xytext=(3, 3), textcoords='offset points', fontsize=8, alpha=0.8, ha='left', color=color)
    
    recent_signals = signals[-5:]  # Last 5 to avoid overlap
    for i, sig in enumerate(recent_signals):
        idx = sig['idx']
        offset_y = -200 - (i % 5) * 150  # Dynamic offset to spread arrows
        plt.annotate(f'SELL {sig["price"]:.0f}\nTP {sig["tp"]:.0f}\nStop {sig["stop"]:.0f}', (dates[idx], prices[idx]), xytext=(0, offset_y),
                     textcoords='offset points', arrowprops=dict(arrowstyle='->', color='red', lw=1),  # Thinner arrow
                     fontsize=8, color='red', fontweight='bold', ha='center',
                     bbox=dict(boxstyle='round,pad=0.3', facecolor='yellow', alpha=0.8))
    
    plt.title(f'Линейный график {symbol} ({interval}) — сигналы 5-3', fontsize=12, fontweight='bold')
    plt.xlabel('Время')
    plt.ylabel('Цена')
    plt.legend(fontsize=9, loc='upper left')
    plt.grid(True, alpha=0.3)
    ax = plt.gca()
    ax.xaxis.set_major_formatter(DateFormatter('%d.%m.%Y %H:%M'))
    plt.xticks(rotation=45)
    plt.tight_layout(pad=2.0)
    buf1 = io.BytesIO()
    fig1.savefig(buf1, format='png', dpi=150, bbox_inches='tight')
    buf1.seek(0)
    img_base64_line = base64.b64encode(buf1.read()).decode('utf-8')
    plt.close(fig1)
    
    # График 2: Свечной
    df_plot = df.copy()
    df_plot.index = pd.to_datetime(df_plot.index)
    df_plot = df_plot.tail(100)  # Last 100 for readability
    addplots = []
    # Adjust indices for tail(100)
    full_len = len(df)
    tail_start = full_len - 100
    peak_relative = [i - tail_start for i in peaks if tail_start <= i < full_len]
    trough_relative = [i - tail_start for i in troughs if tail_start <= i < full_len]
    if peak_relative:
        y_peak = pd.Series(np.nan, index=df_plot.index)
        y_peak.iloc[peak_relative] = df_plot['close'].iloc[peak_relative]
        addplots.append(mpf.make_addplot(y_peak, type='scatter', markersize=50, marker='o', color='red'))
    if trough_relative:
        y_trough = pd.Series(np.nan, index=df_plot.index)
        y_trough.iloc[trough_relative] = df_plot['close'].iloc[trough_relative]
        addplots.append(mpf.make_addplot(y_trough, type='scatter', markersize=50, marker='^', color='green'))
    
    # Fix: Remove date_format, set formatter after
    mpf.plot(df_plot, type='candle', style='charles', volume=True, addplot=addplots,
             title=f'Свечной график {symbol} ({interval})', ylabel='Цена',
             xrotation=45, figsize=(15, 8))
    fig2 = plt.gcf()
    ax2 = fig2.gca()
    ax2.xaxis.set_major_formatter(DateFormatter('%d.%m.%Y %H:%M'))
    buf2 = io.BytesIO()
    fig2.savefig(buf2, format='png', dpi=150, bbox_inches='tight')
    buf2.seek(0)
    img_base64_candle = base64.b64encode(buf2.read()).decode('utf-8')
    plt.close(fig2)
    
    symbols_html = ''.join([f'<option value="{s}" {"selected" if s == symbol else ""}>{s}</option>' for s in symbols])
    timeframes_html = ''.join([f'<option value="{tf}" {"selected" if tf == interval else ""}>{tf}</option>' for tf in timeframes])
    signals_html = ''.join([f'<li>{sig["signal_text"]} ({sig["date"].strftime("%d.%m.%Y %H:%M")})</li>' for sig in signals[-5:]])  # DD.MM.YYYY
    html = f"""
    <html><body style="font-family: Arial; margin: 20px;">
    <h1>Elliott Wave Detector v3.0 (BingX API)</h1>
    <form method="post">
        Символ: <select name="symbol">{symbols_html}</select><br><br>
        Интервал: <select name="interval">{timeframes_html}</select><br><br>
        Distance: <input name="distance" value="{distance}" type="number" min="1"><br><br>
        Prominence: <input name="prominence" value="{prominence}" type="number" min="5"><br><br>
        <input type="submit" value="Анализировать!">
    </form>
    <h2>Результаты: {len(signals)} сигналов</h2>
    <ul>{signals_html}</ul>
    <h3>Бэктест стратегии</h3>
    <p>Winrate: {winrate:.1f}% | Avg P&L: {avg_pnl:.1f}% | Total Trades: {total_trades}</p>
    <h3>График 1: Линейный (с SELL, TP/Stop)</h3>
    <img src="data:image/png;base64,{img_base64_line}" style="max-width:100%; height:auto;">
    <h3>График 2: Свечной</h3>
    <img src="data:image/png;base64,{img_base64_candle}" style="max-width:100%; height:auto;">
    <script>
        setTimeout(function() {{ location.reload(); }}, 30000);  // Auto-refresh every 30s for live
    </script>
    <p><small>Live с BingX API. 5m работает без лагов. Даты DD.MM.YYYY. Prominence 5 для сигналов.</small></p>
    </body></html>
    """
    return render_template_string(html)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=True)
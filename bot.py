import discord
from discord.ext import commands
from discord import app_commands
import random
import datetime
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import json
import os
from threading import Thread
from flask import Flask
from typing import Literal, Optional

# --- Discord Bot 設定 ---
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# --- FlaskでRender用ダミーサーバー ---
app = Flask('')

@app.route('/')
def home():
    return "Bot is running!"

def run():
    app.run(host='0.0.0.0', port=8080)

Thread(target=run).start()

# --- Google Sheets 接続 ---
scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
creds_dict = json.loads(os.getenv("GOOGLE_CREDENTIALS"))
creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
client = gspread.authorize(creds)
sheet = client.open("nosuke_data").sheet1
explore_level_sheet = client.open("nosuke_data").worksheet("explore_levels")
explore_status_sheet = client.open("nosuke_data").worksheet("explore_status")
explore_items_sheet = client.open("nosuke_data").worksheet("explore_items")
dice_streaks_sheet = client.open("nosuke_data").worksheet("dice_streaks")

# --- 定数・初期データ ---
STARTING_COINS = 100
SLOTS = ["🍒", "🍋", "🍊", "🍇", "⭐"]
DAILY_BONUSES = {0: 100, 1: 150, 2: 200, 3: 250, 4: 300, 5: 400, 6: 700}
RANK_BONUSES = [1000, 700, 500, 300, 200]

SPECIAL_ITEMS = [
    "木の実のかご", "光る石", "ぬれたお守り", "古びたコイン", "狐の面",
    "特製おやつ", "祈りの結晶", "金のコイン", "神秘の面"
]

ITEM_DESCRIPTIONS = {
    "木の実のかご": {"emoji": "🍒", "description": "探検中に使うと、残り時間を15分短縮できるよ！"},
    "光る石": {"emoji": "💎", "description": "使うと、次の探検で獲得EXPが1.5倍になるよ！"},
    "ぬれたお守り": {"emoji": "💧", "description": "使うと、次の探検でスーパーチャームの発見率が+20%になるよ！"},
    "古びたコイン": {"emoji": "🪙", "description": "使うと、即100コインが手に入るよ！"},
    "狐の面": {"emoji": "🦊", "description": "使うと、スーパーチャームが1個手に入るよ！"},
    "特製おやつ": {"emoji": "🧺", "description": "探検中に使うと、残り時間を60分短縮できるよ！"},
    "祈りの結晶": {"emoji": "🔮", "description": "次の探検でEXP +50%、発見率 +20%！幻のエリアが出るかも…？"},
    "金のコイン": {"emoji": "🪙✨", "description": "使うと500コインが手に入るよ！"},
    "神秘の面": {"emoji": "🦊🔥", "description": "スーパーチャーム +2、次の探検でEXPアップ！幻のキツネが出るかも？"}
}
# --- JSONファイル読み書き ---
def load_json(filename):
    if os.path.exists(filename):
        with open(filename, "r") as f:
            return json.load(f)
    return {}

def save_json(filename, data):
    with open(filename, "w") as f:
        json.dump(data, f)

# --- ファイル読み込み ---
COIN_FILE = "user_coins.json"
CHARM_FILE = "charms.json"
SUPER_CHARM_FILE = "super_charms.json"
SUPER_CHARM_ACTIVE_FILE = "super_charm_active.json"
BANK_FILE = "bank.json"
LAST_INTEREST_WEEK_FILE = "last_interest_week.json"
DAILY_FILE = "daily_bonus.json"
RANK_FILE = "rank_bonus.json"
EXPLORE_FILE = "explore_status.json"
USED_ITEM_FILE = "used_items.json"

user_coins = load_json(COIN_FILE)
user_charms = load_json(CHARM_FILE)
user_super_charms = load_json(SUPER_CHARM_FILE)
user_super_charm_active = load_json(SUPER_CHARM_ACTIVE_FILE)
user_bank = load_json(BANK_FILE)
last_interest_week = load_json(LAST_INTEREST_WEEK_FILE)
daily_claims = load_json(DAILY_FILE)
rank_claims = load_json(RANK_FILE)
explore_status = load_json(EXPLORE_FILE)
used_items = load_json(USED_ITEM_FILE)

# --- ユーザーデータ行の取得 ---
def get_user_row(user_id):
    records = sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            return i + 2, row  # 1行目はヘッダー
    return None, None

# --- ユーザーが存在しない場合は新規追加 ---
def ensure_user_exists(user_id):
    row_num, row = get_user_row(user_id)
    if row is None:
        new_row = [str(user_id), STARTING_COINS, 0, "", 0, "", 0]
        sheet.append_row(new_row)

# --- コイン管理 ---
def get_coins(user_id):
    _, row = get_user_row(user_id)
    return int(row["coins"]) if row else STARTING_COINS

def set_coins(user_id, amount):
    row_num, row = get_user_row(user_id)
    if row:
        sheet.update_cell(row_num, 2, amount)
    else:
        ensure_user_exists(user_id)
        set_coins(user_id, amount)

# --- チャーム管理 ---
def get_charm_count(user_id):
    _, row = get_user_row(user_id)
    return int(row["charm"]) if row else 0

def set_charm_count(user_id, count):
    row_num, row = get_user_row(user_id)
    if row:
        sheet.update_cell(row_num, 3, count)
    else:
        ensure_user_exists(user_id)
        set_charm_count(user_id, count)

# --- デイリーボーナス管理 ---
def has_received_bonus_today(user_id):
    _, row = get_user_row(user_id)
    today = datetime.datetime.utcnow().date().isoformat()
    return row and row.get("last_bonus") == today

def set_bonus_date(user_id):
    today = datetime.datetime.utcnow().date().isoformat()
    row_num, row = get_user_row(user_id)
    if row:
        sheet.update_cell(row_num, 4, today)
    else:
        ensure_user_exists(user_id)
        set_bonus_date(user_id)

# --- 銀行管理 ---
def get_bank(user_id):
    _, row = get_user_row(user_id)
    return int(row["bank"]) if row else 0

def set_bank(user_id, amount):
    row_num, row = get_user_row(user_id)
    if row:
        sheet.update_cell(row_num, 5, amount)
    else:
        ensure_user_exists(user_id)
        set_bank(user_id, amount)

# --- 利息管理 ---
def apply_weekly_interest():
    now = datetime.datetime.utcnow()
    current_week = f"{now.year}-W{now.isocalendar().week:02d}"
    records = sheet.get_all_records()

    for i, row in enumerate(records):
        user_id = str(row["user_id"])
        last_week = row.get("last_interest", "")
        bank = int(row.get("bank", 0))

        if bank > 0 and last_week != current_week:
            interest = max(1, int(bank * 0.01))
            new_bank = bank + interest
            sheet.update_cell(i + 2, 5, new_bank)
            sheet.update_cell(i + 2, 6, current_week)

# --- スーパーチャーム管理 ---
def get_super_charm_count(user_id):
    _, row = get_user_row(user_id)
    return int(row["super_charm"]) if row else 0

def set_super_charm_count(user_id, count):
    row_num, row = get_user_row(user_id)
    if row:
        sheet.update_cell(row_num, 7, count)
    else:
        ensure_user_exists(user_id)
        set_super_charm_count(user_id, count)


# --- アイテム管理 ---
def get_user_items(user_id):
    records = explore_items_sheet.get_all_records()
    for row in records:
        if str(row["user_id"]) == str(user_id):
            return {item: int(row.get(item, 0)) for item in SPECIAL_ITEMS}
    return {item: 0 for item in SPECIAL_ITEMS}

def add_user_item(user_id, item_name, amount=1):
    records = explore_items_sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            current = int(row.get(item_name, 0))
            col_index = SPECIAL_ITEMS.index(item_name) + 2
            explore_items_sheet.update_cell(i + 2, col_index, current + amount)
            return
    new_row = [str(user_id)] + [0] * len(SPECIAL_ITEMS)
    new_row[SPECIAL_ITEMS.index(item_name) + 1] = amount
    explore_items_sheet.append_row(new_row)

def consume_user_item(user_id, item_name, amount=1):
    items = get_user_items(user_id)
    if items[item_name] >= amount:
        add_user_item(user_id, item_name, -amount)
        return True
    return False
# --- 探検ロケーションと設定 ---
EXPLORE_LOCATIONS = {
    "森": {"emoji": "🌲", "bonus": 1.0, "drop": "木の実のかご"},
    "山": {"emoji": "⛰️", "bonus": 1.1, "drop": "光る石"},
    "川辺": {"emoji": "🏞️", "bonus": 1.2, "drop": "ぬれたお守り"},
    "廃墟": {"emoji": "🏚️", "bonus": 1.3, "drop": "古びたコイン"},
    "神社": {"emoji": "⛩️", "bonus": 1.5, "drop": "狐の面"}
}

EXPLORE_OPTIONS = {
    5: {"min": 0, "max": 30, "charm": False},
    15: {"min": 10, "max": 80, "charm": False},
    30: {"min": 30, "max": 150, "charm": False},
    60: {"min": 50, "max": 200, "charm": True}
}

# --- 探検状態の読み書き ---
def get_explore_status(user_id):
    records = explore_status_sheet.get_all_records()
    for row in records:
        if str(row["user_id"]) == str(user_id):
            return row["end_time"], int(row["minutes"]), row.get("location", "森")
    return None

def set_explore_status(user_id, end_time, minutes, location):
    records = explore_status_sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            explore_status_sheet.update_cell(i + 2, 2, end_time)
            explore_status_sheet.update_cell(i + 2, 3, minutes)
            explore_status_sheet.update_cell(i + 2, 4, location)
            return
    explore_status_sheet.append_row([str(user_id), end_time, minutes, location])

def clear_explore_status(user_id):
    records = explore_status_sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            explore_status_sheet.delete_rows(i + 2)
            return
def is_super_charm_active(user_id):
    return user_super_charm_active.get(user_id, False)

def set_super_charm_active(user_id, active):
    user_super_charm_active[user_id] = active
    save_json(SUPER_CHARM_ACTIVE_FILE, user_super_charm_active)

# --- 探検レベルと経験値 ---
def get_required_exp(level: int) -> int:
    table = {1: 50, 2: 100, 3: 150, 4: 200, 5: 300, 6: 400, 7: 500, 8: 600, 9: 800}
    return table.get(level, 9999)

def get_explore_data(user_id):
    records = explore_level_sheet.get_all_records()
    for row in records:
        if str(row["user_id"]) == str(user_id):
            return int(row["level"]), int(row["exp"])
    return 1, 0

def set_explore_data(user_id, level, exp):
    records = explore_level_sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            explore_level_sheet.update_cell(i + 2, 2, level)
            explore_level_sheet.update_cell(i + 2, 3, exp)
            return
    explore_level_sheet.append_row([str(user_id), level, exp])

def add_explore_exp(user_id: str, gained_exp: int):
    level, exp = get_explore_data(user_id)
    exp += gained_exp
    while exp >= get_required_exp(level) and level < 10:
        exp -= get_required_exp(level)
        level += 1
    set_explore_data(user_id, level, exp)
    return level

def get_explore_bonus(level: int):
    bonus = 1.0
    charm_bonus = 0.0
    if level >= 2: bonus += 0.05
    if level >= 4: bonus += 0.05
    if level >= 7: bonus += 0.05
    if level >= 3: charm_bonus += 0.02
    if level >= 6: charm_bonus += 0.05
    if level >= 9: charm_bonus += 0.10
    return bonus, charm_bonus

#連勝データの取得
def get_dice_streak(user_id):
    records = dice_streaks_sheet.get_all_records()
    for row in records:
        if str(row["user_id"]) == str(user_id):
            return int(row.get("current", 0)), int(row.get("max", 0))
    return 0, 0

#連勝データの更新
def set_dice_streak(user_id, current, max_streak):
    records = dice_streaks_sheet.get_all_records()
    for i, row in enumerate(records):
        if str(row["user_id"]) == str(user_id):
            dice_streaks_sheet.update_cell(i + 2, 2, current)
            dice_streaks_sheet.update_cell(i + 2, 3, max_streak)
            return
    dice_streaks_sheet.append_row([str(user_id), current, max_streak])

@bot.tree.command(name="explore", description="探検に出かけよう！")
@app_commands.describe(minutes="探検時間（5, 15, 30, 60）", location="探検場所")
async def explore(interaction: discord.Interaction, minutes: Literal[5, 15, 30, 60], location: Literal["森", "山", "川辺", "廃墟", "神社"]):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)

    if get_explore_status(user_id):
        await interaction.followup.send("🧭 すでに探検中だよ！")
        return

    now = datetime.datetime.utcnow()
    end_time = now + datetime.timedelta(minutes=minutes)
    set_explore_status(user_id, end_time.isoformat(), minutes, location)

    msg = f"{EXPLORE_LOCATIONS[location]['emoji']} **{location}** へ {minutes}分の探検に出発したよ！\n⏳ 終了予定: <t:{int(end_time.timestamp())}:R>"

    if EXPLORE_OPTIONS[minutes]["charm"] and get_super_charm_count(user_id) > 0:
        set_super_charm_count(user_id, get_super_charm_count(user_id) - 1)
        set_super_charm_active(user_id, True)
        msg += "\n🌟 スーパーチャームを使って報酬が2倍になるよ！"

    await interaction.followup.send(msg)
@bot.tree.command(name="collect_explore", description="探検の報酬を受け取るよ！")
async def collect_explore(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)

    status = get_explore_status(user_id)
    if not status:
        await interaction.followup.send("🧭 探検中じゃないみたい！まずは `/explore` で出発してね！")
        return

    end_time_str, minutes, location = status
    end_time = datetime.datetime.fromisoformat(end_time_str)
    now = datetime.datetime.utcnow()

    if now < end_time:
        remaining = (end_time - now).seconds // 60
        await interaction.followup.send(f"⏳ まだ探検中だよ！あと {remaining} 分待ってね！")
        return

    used_items.setdefault(user_id, {})  # 安全に初期化

    gained_exp = minutes
    exp_msg = ""

    if used_items[user_id].get("光る石"):
        gained_exp = int(gained_exp * 1.5)
        used_items[user_id].pop("光る石")
        exp_msg += "\n💎 光る石の効果でEXPが1.5倍になったよ！"

    if used_items[user_id].get("祈りの結晶"):
        gained_exp = int(gained_exp * 1.5)
        used_items[user_id].pop("祈りの結晶")
        exp_msg += "\n🔮 祈りの結晶の効果でEXPがさらに1.5倍になったよ！"

    if used_items[user_id].get("神秘の面"):
        gained_exp = int(gained_exp * 1.2)
        used_items[user_id].pop("神秘の面")
        exp_msg += "\n🦊🔥 神秘の面の効果でEXPが1.2倍になったよ！"

    level = add_explore_exp(user_id, gained_exp)
    bonus_rate, charm_rate = get_explore_bonus(level)

    charm_msg = ""

    if used_items[user_id].get("ぬれたお守り"):
        charm_rate += 0.2
        used_items[user_id].pop("ぬれたお守り")
        charm_msg += "\n💧 ぬれたお守りの効果でスーパーチャーム発見率がアップしてるよ！"

    if used_items[user_id].get("祈りの結晶"):
        charm_rate += 0.2
        used_items[user_id].pop("祈りの結晶")
        charm_msg += "\n🔮 祈りの結晶の効果で発見率がさらにアップしてるよ！"

    if used_items[user_id].get("幻のエリア"):
        used_items[user_id].pop("幻のエリア")
        EXPLORE_LOCATIONS["星降る丘"] = {
            "emoji": "🌌",
            "bonus": 2.0,
        }
        location = "星降る丘"

    if used_items[user_id].get("幻のキツネ"):
        used_items[user_id].pop("幻のキツネ")
        add_user_item(user_id, "狐の面")
        charm_msg += "\n🦊✨ 幻のキツネが現れて、狐の面を1つくれたよ！"

    save_json(USED_ITEM_FILE, used_items)

    config = EXPLORE_OPTIONS[minutes]
    base_reward = random.randint(config["min"], config["max"])
    location_bonus = EXPLORE_LOCATIONS[location]["bonus"]
    reward = int(base_reward * bonus_rate * location_bonus)

    if is_super_charm_active(user_id):
        reward *= 2
        set_super_charm_active(user_id, False)
        charm_msg += "\n🌟 スーパーチャームの効果で報酬が2倍になったよ！"

    coins = get_coins(user_id) + reward
    set_coins(user_id, coins)

    msg = f"🎒 探検から帰ってきたよ！{reward}コインを見つけた！\n🧭 探検EXP +{gained_exp}（Lv.{level}){charm_msg}{exp_msg}"

    drop_chance = 0.12
    if random.random() < drop_chance:
        drop_item = EXPLORE_LOCATIONS[location]["drop"]
        add_user_item(user_id, drop_item)
        msg += f"\n🎁 特殊ドロップ発見！**{drop_item}** を手に入れた！（所持数 +1）"

    clear_explore_status(user_id)
    msg += f"\n💰 現在のコイン残高: {coins}"
    await interaction.followup.send(msg)

@bot.tree.command(name="use_item", description="特殊アイテムを使うよ！")
@app_commands.describe(item_name="使いたいアイテムの名前")
async def use_item(interaction: discord.Interaction, item_name: Literal[*SPECIAL_ITEMS]):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    items = get_user_items(user_id)

    if items.get(item_name, 0) <= 0:
        await interaction.followup.send(f"❌ {item_name} を持っていないよ！")
        return

    if item_name in ["木の実のかご", "特製おやつ"]:
        status = get_explore_status(user_id)
        if not status:
            await interaction.followup.send("🧭 探検中じゃないと使えないよ！")
            return

        end_time_str, minutes, location = status
        end_time = datetime.datetime.fromisoformat(end_time_str)
        now = datetime.datetime.utcnow()

        reduction = 15 if item_name == "木の実のかご" else 60
        new_end_time = end_time - datetime.timedelta(minutes=reduction)
        if new_end_time < now:
            new_end_time = now + datetime.timedelta(seconds=5)

        set_explore_status(user_id, new_end_time.isoformat(), minutes, location)
        add_user_item(user_id, item_name, -1)
        await interaction.followup.send(f"{ITEM_DESCRIPTIONS[item_name]['emoji']} {item_name} を使って、探検時間を短縮したよ！")
        return

    if item_name in ["光る石", "ぬれたお守り", "祈りの結晶", "神秘の面"]:
        used_items.setdefault(user_id, {})
        used_items[user_id][item_name] = True
        save_json(USED_ITEM_FILE, used_items)
        add_user_item(user_id, item_name, -1)
        await interaction.followup.send(f"{ITEM_DESCRIPTIONS[item_name]['emoji']} {item_name} を使ったよ！次の探検に効果があるよ！")
        return

    if item_name == "古びたコイン":
        add_user_item(user_id, item_name, -1)
        coins = get_coins(user_id) + 100
        set_coins(user_id, coins)
        await interaction.followup.send("🪙 古びたコインを使って、100コインを手に入れたよ！")
        return

    if item_name == "金のコイン":
        add_user_item(user_id, item_name, -1)
        coins = get_coins(user_id) + 500
        set_coins(user_id, coins)
        await interaction.followup.send("🪙✨ 金のコインを使って、500コインを手に入れたよ！")
        return

    if item_name == "狐の面":
        add_user_item(user_id, item_name, -1)
        count = get_super_charm_count(user_id) + 1
        set_super_charm_count(user_id, count)
        await interaction.followup.send("🦊 狐の面を使って、スーパーチャームを1個手に入れたよ！")
        return

    await interaction.followup.send("❓ そのアイテムはまだ使えないみたい…")

@bot.tree.command(name="combine_items", description="特殊アイテムを合成して強力なアイテムを作ろう！")
async def combine_items(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    items = get_user_items(user_id)

    if items.get("光る石", 0) >= 1 and items.get("ぬれたお守り", 0) >= 1:
        add_user_item(user_id, "光る石", -1)
        add_user_item(user_id, "ぬれたお守り", -1)
        add_user_item(user_id, "祈りの結晶", 1)
        await interaction.followup.send("🔮 光る石 + ぬれたお守り → **祈りの結晶** を合成したよ！")
        return

    if items.get("狐の面", 0) >= 2 and items.get("祈りの結晶", 0) >= 1:
        add_user_item(user_id, "狐の面", -2)
        add_user_item(user_id, "祈りの結晶", -1)
        add_user_item(user_id, "神秘の面", 1)
        await interaction.followup.send("🦊🔥 狐の面×2 + 祈りの結晶 → **神秘の面** を合成したよ！")
        return

    await interaction.followup.send("⚗️ 合成できるアイテムの組み合わせが見つからなかったよ！")
@bot.tree.command(name="slot", description="スロットマシンを回してコインを賭けよう！")
async def slot(interaction: discord.Interaction, bet: int):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)

    if bet <= 0 or bet > coins:
        await interaction.followup.send("⚠️ 賭け金が無効か、コインが足りないよ！")
        return

    roll = [random.choice(SLOTS) for _ in range(3)]
    counts = {symbol: roll.count(symbol) for symbol in set(roll)}
    star_count = roll.count("⭐")

    if len(set(roll)) == 1:
        winnings = bet * 3
        result_text = f"🎉 ジャックポット！{winnings}コイン獲得！"
    elif star_count >= 2:
        winnings = bet  # 実質 +1倍（ベット額は後で引かれる）
        result_text = f"🌟 スターが2つ出た！{bet * 2}コイン獲得！"

    elif star_count == 1:
        winnings = 0
        result_text = f"⭐ スターが1つ出た！賭け金は返金されたよ！"
    elif any(count == 2 for count in counts.values()):
        refund = int(bet * 0.5)
        winnings = -bet + refund
        result_text = f"🔁 2つ一致！{refund}コイン返ってきたよ！"
    else:
        winnings = -bet
        result_text = f"😢 はずれ！{bet}コイン失ったよ…"

    coins += winnings
    set_coins(user_id, coins)

    await interaction.followup.send(
        f"{' | '.join(roll)}\n{result_text}\n💰 現在のコイン残高: {coins}"
    )

@bot.tree.command(name="buy_charm", description="ラッキーチャームを購入するよ")
async def buy_charm(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)

    if coins < 300:
        await interaction.followup.send("💸 コインが足りないよ！")
        return

    coins -= 300
    set_coins(user_id, coins)

    current = get_charm_count(user_id)
    set_charm_count(user_id, current + 1)

    await interaction.followup.send(f"🧧 ラッキーチャームを1個購入したよ！現在の所持数：{current + 1}")

@bot.tree.command(name="daily", description="毎日コインをもらえるよ！")
async def daily(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)

    if has_received_bonus_today(user_id):
        await interaction.followup.send("🕒 今日はもうデイリーボーナスを受け取ったよ！また明日ね！")
        return

    today = datetime.datetime.utcnow().weekday()
    base_bonus = DAILY_BONUSES.get(today, 100)

    charm_count = get_charm_count(user_id)
    if charm_count > 0:
        bonus = int(base_bonus * 1.5)
        set_charm_count(user_id, charm_count - 1)
        charm_msg = f"🧧 ラッキーチャームの効果で報酬が1.5倍になったよ！（残り {charm_count - 1}個）\n"
    else:
        bonus = base_bonus
        charm_msg = ""

    coins = get_coins(user_id) + bonus
    set_coins(user_id, coins)
    set_bonus_date(user_id)

    weekday_names = ["月曜日", "火曜日", "水曜日", "木曜日", "金曜日", "土曜日", "日曜日"]
    weekday_name = weekday_names[today]

    await interaction.followup.send(
        f"{charm_msg}🎁 {weekday_name}のデイリーボーナス！{bonus}コインをゲットしたよ！\n💰 現在のコイン残高: {coins}"
    )

@bot.tree.command(name="deposit", description="銀行にコインを預けるよ")
async def deposit(interaction: discord.Interaction, amount: int):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)
    bank = get_bank(user_id)

    if amount <= 0 or coins < amount:
        await interaction.followup.send("⚠️ 金額が無効か、コインが足りないよ！")
        return

    coins -= amount
    bank += amount
    set_coins(user_id, coins)
    set_bank(user_id, bank)

    await interaction.followup.send(f"🏦 {amount}コインを銀行に預けたよ！\n💰 残高: {coins} / 銀行: {bank}")

@bot.tree.command(name="withdraw", description="銀行からコインを引き出すよ")
async def withdraw(interaction: discord.Interaction, amount: int):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)
    bank = get_bank(user_id)

    if amount <= 0 or bank < amount:
        await interaction.followup.send("⚠️ 金額が無効か、預金が足りないよ！")
        return

    bank -= amount
    coins += amount
    set_coins(user_id, coins)
    set_bank(user_id, bank)

    await interaction.followup.send(f"💸 {amount}コインを引き出したよ！\n💰 残高: {coins} / 銀行: {bank}")

@bot.tree.command(name="bank", description="銀行の預金残高を確認するよ")
async def bank(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    apply_weekly_interest()
    user_id = str(interaction.user.id)
    bank = get_bank(user_id)
    await interaction.followup.send(f"🏦 あなたの銀行預金残高は **{bank}コイン** だよ！")

@bot.tree.command(name="balance", description="自分のコイン残高を確認するよ")
async def balance(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)
    await interaction.followup.send(f"💰 あなたのコイン残高は {coins} コインだよ！")

@bot.tree.command(name="items", description="所持している特殊アイテムを確認するよ")
async def items(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    items = get_user_items(user_id)

    if all(count == 0 for count in items.values()):
        await interaction.followup.send("📦 特殊アイテムはまだ持っていないみたい！探検で見つけてみよう！")
        return

    item_emojis = {name: ITEM_DESCRIPTIONS[name]["emoji"] for name in SPECIAL_ITEMS}
    lines = [
        f"{item_emojis.get(name, '📦')} **{name}**：{count}個"
        for name, count in items.items() if count > 0
    ]
    msg = "🎒 あなたの特殊アイテム一覧：\n" + "\n".join(lines)
    await interaction.followup.send(msg)

@bot.tree.command(name="item_info", description="特殊アイテムの効果を確認するよ")
@app_commands.describe(item_name="調べたいアイテムの名前（省略すると一覧表示）")
async def item_info(
    interaction: discord.Interaction,
    item_name: Optional[Literal[*SPECIAL_ITEMS]] = None
):
    await interaction.response.defer(thinking=True)

    if item_name:
        info = ITEM_DESCRIPTIONS.get(item_name)
        if not info:
            await interaction.followup.send("そのアイテムの情報は見つからなかったよ…")
            return
        emoji = info["emoji"]
        description = info["description"]
        await interaction.followup.send(f"{emoji} **{item_name}** の効果：\n{description}")
    else:
        lines = [
            f"{data['emoji']} **{name}**：{data['description']}"
            for name, data in ITEM_DESCRIPTIONS.items()
        ]
        msg = "📚 **特殊アイテムの効果一覧**：\n" + "\n".join(lines)
        await interaction.followup.send(msg)

@bot.tree.command(name="explore_level", description="探検レベルと経験値を確認するよ！")
async def explore_level_check(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    level, exp = get_explore_data(user_id)
    required = get_required_exp(level)
    await interaction.followup.send(f"🧭 探検レベル: Lv.{level}\n📈 経験値: {exp} / {required}")

@bot.tree.command(name="dice_guess", description="サイコロの合計が偶数か奇数かを当てよう！")
@app_commands.describe(guess="偶数か奇数を選んでね")
async def dice_guess(interaction: discord.Interaction, guess: Literal["偶数", "奇数"]):
    await interaction.response.defer(thinking=True)
    user_id = str(interaction.user.id)
    coins = get_coins(user_id)

    if coins > 100:
        await interaction.followup.send("🦊 このゲームはコインが100以下のときだけ遊べるよ！")
        return

    now = datetime.datetime.utcnow()
    cooldowns = load_json("dice_cooldowns.json")
    last_play = cooldowns.get(user_id)

    if last_play:
        last_time = datetime.datetime.fromisoformat(last_play)
        if (now - last_time).total_seconds() < 30:
            remaining = 30 - int((now - last_time).total_seconds())
            await interaction.followup.send(f"⏳ クールタイム中だよ！あと {remaining} 秒待ってね！")
            return

    die1 = random.randint(1, 6)
    die2 = random.randint(1, 6)
    total = die1 + die2
    result = "偶数" if total % 2 == 0 else "奇数"

    cooldowns[user_id] = now.isoformat()
    save_json("dice_cooldowns.json", cooldowns)

    current, max_streak = get_dice_streak(user_id)

    if guess == result:
        current += 1
        if current > max_streak:
            max_streak = current
        reward = 10 * current
        coins += reward
        set_coins(user_id, coins)
        msg = (
            f"🎉 正解！サイコロの目は {die1} と {die2}（合計 {total} → {result}）\n"
            f"🔥 連勝数: {current}（最高記録: {max_streak}） → 報酬 {reward}コイン！\n"
            f"💰 現在の残高: {coins}"
        )
    else:
        current = 0
        msg = (
            f"😢 残念！サイコロの目は {die1} と {die2}（合計 {total} → {result}）\n"
            f"💨 連勝がリセットされちゃった…（最高記録: {max_streak}）"
        )

    set_dice_streak(user_id, current, max_streak)
    await interaction.followup.send(msg)

# --- Bot起動 ---
@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"Logged in as {bot.user}!")

bot.run(os.getenv("DISCORD_TOKEN"))
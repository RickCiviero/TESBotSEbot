import os
from threading import Thread
from flask import Flask, make_response
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram import constants

TOKEN = "8578619313:AAHRyfKU2DeX8ObblI24l4NlQeI-LPHgxts"

# --- KEEP ALIVE SERVER ---
# This tiny web server tells the hosting provider "I am alive"
# It listens on port 8080 (or whatever the environment provides)
flask_app = Flask(__name__)

@flask_app.route('/')
def index():
    return "Bot is running!"

@flask_app.route('/healthz')
def healthz():
    # Render/Health checks look for a 200 OK response
    return make_response("OK", 200)

def run_http_server():
    # Render requires the app to listen on port 10000 or the $PORT env variable.
    # We default to 8080 if not set.
    port = int(os.environ.get("PORT", 8080))
    flask_app.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run_http_server)
    t.daemon = True # Daemon threads exit when the main program exits
    t.start()

# --- GLOBAL STATE STRINGS ---
initial_standard_state_string = "unused/0/standard/non_peaceful"
initial_caravan_state_string = "unused/0/caravan/non_peaceful"

# --- HELPER: BATTLE DESCRIPTIONS ---

def get_status_description(status):
    s = status.lower()
    desc = {
        "bane": "<b>Bane</b>: This unit is dealt 1 true damage at the start of each of its turns",
        "blind": "<b>Blind</b>: This unit considers all units to be opposing units. If this unit engages, it can only target the strongest adjacent unit",
        "daze": "<b>Daze</b>: This unit cannot roll dice on the same turn it moves,and it cannot move on the same turn it rolls dice. At the end of this unit’s turn, remove this die.",
        "fear": "<b>Fear</b>: The effects of this unit’s non-Combat skills are ignored. This effect does not apply to skill dice already in active slots or the cooldown track.",
        "maim": "<b>Maim</b>: When this unit rolls Combat skill dice, the total damage rolled is reduced by half, then rounded down. This effect does not apply to true damage",
        "stealth": "<b>Stealth</b>: This unit can only be targeted by opposing units that were adjacent to it at the start of the current turn. After this unit deals damage, this die is removed",
        "stun": "<b>Stun</b>: Unit cannot act this turn."
    }
    return desc.get(s, f"<b>{status.capitalize()}</b>")

def get_keyword_description(keyword, province=None):
    kw = keyword.lower()
    
    if kw == "native" and province:
        p = province.replace('_', ' ').title()
        if province in ['black_marsh', 'skyrim', 'cyrodiil']: 
            return f"No Native reaction for {p}."
        if province == 'morrowind':
            return f"<b>Native ({p})</b>: After this unit is engaged by an opposing unit, apply a Blind status die to the opposing unit"
        elif province == 'high_rock':
            return f"<b>Native ({p})</b>: After this unit is defeated, all allied units heal for HP equal to the current unrest"
        elif province == 'valenwood':
            return f"<b>Native ({p})</b>: When this unit is dealt damage by non-adjacent units, its defense is increased by 1 for that engage"
        return f"<b>Native ({p})</b>: No effect."

    descriptions = {
        # REACTION KEYWORDS
        "chilblain": "<b>Chilblain</b>: After this unit is engaged by an adventurer who is not using a weapon, that adventurer gains light fatigue equal to # of players",
        "dispel": "<b>Dispel</b>: After this unit is engaged by an adventurer in Magic Battle Form or by a Daedra unit, this unit deals # of players true damage to the engaging unit, even if defeated",
        "divert": "<b>Divert</b>: This unit cannot lose its last HP unless it is already at 1 HP prior to taking damage",
        "dodge": "<b>Dodge</b>: When this unit is engaged by an opposing unit, prevent damage dealt to this unit equal to the number of rolled skill dice that do not deal damage",
        "elusive": "<b>Elusive</b>: This unit prevents all damage (including true damage) dealt by units that were not adjacent to it at the start of the current turn",
        "ethereal": "<b>Ethereal</b>: When this unit is dealt damage by an adventurer not in Magic Bettle Form, this unit prevents # of players damage",
        "instigate": "<b>Instigate</b>: After this unit is defeated, each adventurer immediately draws a random level 1 enemy and deploys it to the closest unoccupied hex to them",
        "ironbark": "<b>Iron Bark</b>: When this unit is dealt damage by non-adjacent units, its defense is increased by 1 for that engage",
        "penumbra": "<b>Penumbra</b>: After this unit is defeated, it replaces the weakest allied non-quest unit and assumes that unit’s HP and status dice. The replaced unit is returned to its enemy bag",
        "rally": "<b>Rally</b>: After this unit is defeated, if it is not the last enemy in play, deploy an enemy of the next lowest level to the hex where this unit was defeated. Then, return this unit to its enemy bag",
        "reward": "<b>Reward</b>: After this unit defeated, each adventurer chooses and gains 1 of the following: 1 legendary item; 5 tenacity; advance Health stat by 1, if possible",
        "riposte": "<b>Riposte</b>: Each turn, the first time this unit is dealt damage by an adjacent opposing unit, this unit will then deal # damage back, so long as it was not defeated",
        "rot": "<b>Rot</b>: After this unit is defeated by an adventurer, that adventurer gains 1 overfatigue",
        "shatter": "<b>Shatter</b>: ach turn, the first time this unit is engaged by an adventurer who is not overtaxing a weapon, that adventurer must discard a weapon from a ready slot after the engage",
        "stalwart": "<b>Stalwart</b>: This unit cannot lose more than 1 HP in a single turn",
        # PHASE 1-5 KEYWORDS
        "lord": "<b>Lord</b>: At the start of this unit’s turn, set aside a level 5 Daedra from the enemy bag. If no level 5 Daedra are available, this unit increases its Combat stat by 2 for its engage this turn. At the end of this unit’s turn, deploy the set-aside unit to the closest unoccupied hex.",
        "motivate": "<b>Motivate</b>: At the start of this unit’s turn, all adjacent allied units gain 1 tenacity, and all adjacent opposing units lose 1 tenacity",
        "recover": "<b>Recover</b>: At the start of this unit’s turn, it heals for # of players HP",
        "restrain": "<b>Restrain</b>: After this unit’s movement, all opposing units within 3 hexes of this unit are moved 1 hex closer to it if possible",
        "rush": "<b>Rush</b>: If this unit cannot target an opposing unit after its movement, it moves a second time instead",
        "swap": "<b>Swap</b>: This unit treats occupied hexes as unoccupied. When it moves into an occupied hex, its occupant is placed in the hex this unit moved out of",
        "swift": "<b>Swift</b>: This unit’s movement is equal to the current round (Fatigue Rounds = 6)",
        "burn": "<b>Burn</b>: After this unit determines its target, the target must choose to lose 1 tenacity, discard 1 item, or deal itself 1 true damage",
        "detection": "<b>Detection</b>: This unit ignores Stealth status dice when targeting",
        "disrupt": "<b>Disrupt</b>: When this unit determines a target, its target must exhaust 1 die from its active slots",
        "smite": "<b>Smite</b>: If this unit is not targeting all party members on its turn, its Combat stat is doubled",
        "steal": "<b>Steal</b>: When this unit determines a target, roll 1 D6. If the result is greater than or equal to its target’s current HP, that target discards a non-food item from a ready slot",
        "vision": "<b>Vision</b>: This unit ignores sight restrictions",
        "aggressive": "<b>Aggressive</b>: After rolling enemy Combat dice, this unit rerolls all misses 1 time before dealing damage to its target",
        "arcane": "<b>Arcane</b>: The damage dealt by this unit is true damage",
        "bane": "<b>Bane</b>: After this unit’s engage, apply a Bane status die to this unit’s target",
        "bladed": "<b>Bladed</b>: When engaging an adjacent target, this unit deals an additional 2 damage to its target",
        "blind": "<b>Blind</b>: After this unit’s engage, apply a Blind status die to this unit’s target",
        "daze": "<b>Daze</b>: After this unit’s engage, apply a Daze status die to this unit’s target",
        "enfeeble": "<b>Enfeeble</b>: After this unit’s engage, its target gains # light fatigue",
        "intimidate": "<b>Intimidate</b>: After this unit’s engage, apply a Fear status die to this unit’s target. If the target already has a Fear status die, remove it instead",
        "maim": "<b>Maim</b>: After this unit’s engage, apply a Maim status die to this unit’s target",
        "subdue": "<b>Subdue</b>: Before this unit deals damage, its target loses tenacity equal to the amount of damage dealt",
        "true strike": "<b>True Strike</b>: If all of this unit’s rolled enemy Combat dice result in a 1, this unit deals true damage",
        "unbridled": "<b>Unbridled</b>: Before this unit deals damage, roll 1 D6. If the result is 3-6, the damage it rolled will be dealt as true damage, and this unit deals 1 additional true damage to each adventurer. If this battle takes place in High Rock, also increase unrest by 1 on a result of 3-6",
        "vindicative": "<b>Vindicative</b>: This unit increases its Combat stat by the number of opposing adventurers",
        "vinesnare": "<b>Vinesnare</b>: After this unit’s engage, its target must drain 1 available Combat skill die",
        # PHASE 7
        "bide": "<b>Bide</b>: If this unit does not move on its turn, it heals for 2 HP at the end of its turn",
        "decay": "<b>Decay</b>: At the end of this unit’s turn, it is dealt 1 true damage",
        "necromancy": "<b>Necromancy</b>: At the end of this unit’s turn, deploy the top unit of the defeated stack to the closest unoccupied hex to this unit with # of players HP. This new enemy does not take a turn this round",
        "necrotic": "<b>Necrotic</b>: At the end of this unit’s turn, it deals all adjacent units 1 true damage",
        "ritual": "<b>Ritual</b>: At the end of this unit’s turn, all allied units in sight heal for #",
        "siphon": "<b>Siphon</b>: At the end of this unit’s turn, remove 1 HP from each non-quest unit within range. Place all HP removed under this unit’s chip (may exceed Health stat)"
    }
    return descriptions.get(kw, f"<b>{keyword.capitalize()}</b>: Effect applied.")

def format_log(log_list):
    if not log_list: return ""
    return "\n\n<b>Selected Keywords:</b>\n" + "\n".join([f"• {item}" for item in log_list])

# --- HELPER: KEYBOARDS ---

def create_town_action_keyboard(is_square_used, state_str):
    base_buttons = [
        InlineKeyboardButton("Shop", callback_data=f'action_town_shop/{state_str}'),
        InlineKeyboardButton("Trainer", callback_data=f'action_town_trainer/{state_str}'),
        InlineKeyboardButton("Inn", callback_data=f'action_town_inn/{state_str}'),
        InlineKeyboardButton("Quest Board", callback_data=f'action_town_quest/{state_str}'),
        InlineKeyboardButton("Guild Kiosk", callback_data=f'action_town_guild/{state_str}'),
        InlineKeyboardButton("Alchemy Station", callback_data=f'action_town_alchemy/{state_str}')
    ]
    if not is_square_used:
        base_buttons.insert(5, InlineKeyboardButton("Town Square", callback_data=f'action_town_square/{state_str}'))
    return InlineKeyboardMarkup([[btn] for btn in base_buttons])

def create_yes_no_keyboard(state_str):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Yes", callback_data=f'town_action_more_yes/{state_str}'), InlineKeyboardButton("No", callback_data=f'town_action_more_no/{state_str}')]])

def create_xp_spend_yes_no_keyboard(eod_type):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Yes", callback_data=f'xp_spend_yes/{eod_type}'), InlineKeyboardButton("No", callback_data=f'xp_spend_no/{eod_type}')]])

def create_xp_options_keyboard(eod_type):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Attribute", callback_data=f'xp_use_attribute/{eod_type}'), InlineKeyboardButton("Cooldown", callback_data=f'xp_use_cooldown/{eod_type}'), InlineKeyboardButton("Tenacity", callback_data=f'xp_use_tenacity/{eod_type}')]])

def create_status_keyboard(prefix, turn_count):
    statuses = ["Bane", "Blind", "Daze", "Fear", "Maim", "Stealth"]
    keyboard = []
    rows = [statuses[i:i+3] for i in range(0, len(statuses), 3)]
    for row in rows:
        keyboard.append([InlineKeyboardButton(s, callback_data=f'{prefix}_status_select_{s.lower()}/{turn_count}') for s in row])
    keyboard.append([InlineKeyboardButton("All statuses selected/No statuses", callback_data=f'{prefix}_status_done/{turn_count}')])
    return InlineKeyboardMarkup(keyboard)

def create_adventurer_action_keyboard(move_count, has_engaged, turn_count, active_statuses=[]):
    buttons = []
    is_dazed = 'daze' in active_statuses
    
    allow_move = True
    allow_engage = True
    
    if is_dazed:
        if move_count > 0: allow_engage = False
        if has_engaged: allow_move = False

    # 1. Move
    if move_count < 2 and move_count != 3 and allow_move:
        if move_count == 0 and not has_engaged: buttons.append(InlineKeyboardButton("Move (1st action)", callback_data=f'adv_move/1/False/{turn_count}'))
        elif move_count == 1 and not has_engaged: buttons.append(InlineKeyboardButton("Move (2nd action)", callback_data=f'adv_move/2/False/{turn_count}'))
        elif move_count == 0 and has_engaged: buttons.append(InlineKeyboardButton("Move (1st action)", callback_data=f'adv_move/1/True/{turn_count}'))
    
    # 2. Engage
    if move_count != 2 and allow_engage:
        if not has_engaged: buttons.append(InlineKeyboardButton("Engage (1st)", callback_data=f'adv_engage_first/{move_count}/{turn_count}'))
        else: buttons.append(InlineKeyboardButton("Engage (> 1st)", callback_data=f'adv_engage_next/{move_count}/{turn_count}'))
    
    # 3. Class Ability
    state_str_for_ability = f"{move_count}/{has_engaged}/{turn_count}"
    buttons.append(InlineKeyboardButton("Use Class Ability", callback_data=f'adv_ability/{state_str_for_ability}'))
    
    # 4. Explore
    if move_count == 0 and allow_move:
        buttons.append(InlineKeyboardButton("Explore [Delve only]", callback_data=f'adv_explore/{state_str_for_ability}'))

    keyboard = []
    if buttons:
        keyboard.append([b for b in buttons if 'Move' in b.text])
        keyboard.append([b for b in buttons if 'Engage' in b.text])
        keyboard.append([b for b in buttons if 'Ability' in b.text or 'Explore' in b.text])
        keyboard = [row for row in keyboard if row]
        
    keyboard.append([InlineKeyboardButton("Go to next Adventurer or Companions Turns", callback_data=f'turn_adventurer_complete/{turn_count}')])
    return InlineKeyboardMarkup(keyboard)

def create_engage_difficulty_keyboard(move_count, turn_count):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Apprentice", callback_data=f'adv_engage_cost/apprentice/{move_count}/{turn_count}'), InlineKeyboardButton("Adept", callback_data=f'adv_engage_cost/adept/{move_count}/{turn_count}'), InlineKeyboardButton("Expert", callback_data=f'adv_engage_cost/expert/{move_count}/{turn_count}')]])

def create_unit_phase_keyboard(prefix, phase_code, turn_count, has_fear=False):
    keywords = []
    next_callback = ""
    
    if phase_code == 'p1': 
        keywords = ["Lord", "Motivate", "Recover"]
        next_callback = f'{prefix}_phase2_menu/{turn_count}'
    elif phase_code == 'p2': 
        keywords = ["Restrain", "Rush", "Swap", "Swift"]
        next_callback = f'{prefix}_move_text/{turn_count}'
    elif phase_code == 'p4': 
        keywords = ["Burn", "Detection", "Disrupt", "Smite", "Steal", "Vision", "Native"]
        next_callback = f'{prefix}_phase5_menu/{turn_count}'
    elif phase_code == 'p5': 
        keywords = ["Aggressive", "Arcane", "Bane", "Bladed", "Blind", "Daze", "Enfeeble", "Intimidate", "Maim", "Subdue", "True Strike", "Unbridled", "Vindicative", "Vinesnare"]
        if prefix == 'comp': next_callback = f'{prefix}_phase6_menu/{turn_count}' 
        else: next_callback = f'{prefix}_target_choice/{turn_count}'
    elif phase_code == 'p7': 
        keywords = ["Bide", "Decay", "Lord", "Necromancy", "Necrotic", "Ritual", "Siphon"]
        next_callback = f'turn_{prefix}_complete/{turn_count}'

    keyboard = []
    rows = [keywords[i:i+3] for i in range(0, len(keywords), 3)]
    for row in rows:
        keyboard.append([InlineKeyboardButton(k, callback_data=f'{prefix}_kw_{phase_code}_{k.lower().replace(" ", "")}/{turn_count}') for k in row])
        
    keyboard.append([InlineKeyboardButton("All keywords selected/No keywords", callback_data=next_callback)])
    return InlineKeyboardMarkup(keyboard)

def create_reaction_type_keyboard(prefix, turn_count, move_count=0):
    state_suffix = f"/{move_count}" if prefix == 'adv' else ""
    if prefix == 'enemy':
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("Target: Player", callback_data=f'{prefix}_react_type_player/{turn_count}')],
            [InlineKeyboardButton("Target: Companion", callback_data=f'{prefix}_react_type_comp/{turn_count}')],
            [InlineKeyboardButton("No More Targets", callback_data=f'{prefix}_react_finish/{turn_count}')]
        ])
    else:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("Add Enemy Target", callback_data=f'{prefix}_react_type_enemy/{turn_count}{state_suffix}')],
            [InlineKeyboardButton("No More Targets", callback_data=f'{prefix}_react_finish/{turn_count}{state_suffix}')]
        ])

def create_reaction_keyword_keyboard(prefix, turn_count, move_count=0):
    state_suffix = f"/{move_count}" if prefix == 'adv' else ""
    keywords = ["Chilblain", "Dispel", "Divert", "Dodge", "Elusive", "Ethereal", "Instigate", "Iron Bark", "Penumbra", "Rally", "Reward", "Riposte", "Rot", "Shatter", "Stalwart", "Native"]
    keyboard = []
    rows = [keywords[i:i+3] for i in range(0, len(keywords), 3)]
    for row in rows:
        keyboard.append([InlineKeyboardButton(k, callback_data=f'{prefix}_react_kw_{k.lower().replace(" ", "")}/{turn_count}{state_suffix}') for k in row])
    
    keyboard.append([InlineKeyboardButton("Finish this Target", callback_data=f'{prefix}_react_target_done/{turn_count}{state_suffix}')])
    return InlineKeyboardMarkup(keyboard)

def create_native_province_keyboard(origin, state_str):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Black Marsh", callback_data=f'{origin}_native_province/black_marsh/{state_str}'), InlineKeyboardButton("Morrowind", callback_data=f'{origin}_native_province/morrowind/{state_str}')],
        [InlineKeyboardButton("High Rock", callback_data=f'{origin}_native_province/high_rock/{state_str}'), InlineKeyboardButton("Skyrim", callback_data=f'{origin}_native_province/skyrim/{state_str}')],
        [InlineKeyboardButton("Cyrodiil", callback_data=f'{origin}_native_province/cyrodiil/{state_str}'), InlineKeyboardButton("Valenwood", callback_data=f'{origin}_native_province/valenwood/{state_str}')]
    ])

# --- COMMAND HANDLERS ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "Welcome to the unofficial bot for the book-keeping of <b>The Elder Scrolls: Betrayal of the Second Era</b>\n\nUse /gamephase to start your game phase\nUse /battleround to start a battle round"
    await update.message.reply_text(text)

async def gamephase(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = """This is the bookkeeping aid for the <b>Game Phases</b>!

• If it is <b>not</b> Day 1, increase the Day Dial by 1.

What day is it? 🗓️"""
    keyboard = [[InlineKeyboardButton("1", callback_data='day_1'), InlineKeyboardButton("2-12", callback_data='day_2_12'), InlineKeyboardButton("> 12", callback_data='day_over_12')]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=constants.ParseMode.HTML)

async def battleround(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "<b>Battle round</b>\n\nAid to go through each round of battle"
    keyboard = [[InlineKeyboardButton("Start Round Phase", callback_data='round_start')]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=constants.ParseMode.HTML)

# --- MAIN CALLBACK HANDLER ---

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    parts = query.data.split('/')
    callback_data = parts[0]
    
    # --- STATE INIT ---
    square_state, current_action_count, town_type, encounter_type = "unused", 0, "standard", "non_peaceful"
    if len(parts) > 3 and ('town' in callback_data or 'reward' in callback_data or 'loc_' in callback_data):
        if len(parts) >= 5:
            square_state = parts[1]
            current_action_count = int(parts[2])
            town_type = parts[3]
            encounter_type = parts[4]

    # Combat State Vars (Battle Phase)
    move_count, engaged_this_turn, adv_turn_count, comp_turn_count, enemy_turn_count = 0, False, 1, 1, 1
    
    # State Extraction for Battle
    if callback_data.startswith('adv_'):
        if len(parts) >= 4:
            if 'engage_cost' in callback_data: move_count, engaged_this_turn, adv_turn_count = int(parts[2]), True, int(parts[3])
            elif 'native_province' in callback_data: pass 
            elif 'react' in callback_data: pass 
            elif 'status' in callback_data: adv_turn_count = int(parts[1])
            else: move_count, engaged_this_turn, adv_turn_count = int(parts[1]), parts[2] == 'True', int(parts[3])
    elif callback_data.startswith(('comp_', 'enemy_')):
        try:
            val = int(parts[-1])
            if callback_data.startswith('comp'): comp_turn_count = val
            else: enemy_turn_count = val
        except: pass

    text_to_send = ""
    reply_markup_to_send = None

    # =========================================================================
    # === BATTLE ROUND LOGIC ===
    # =========================================================================

    if callback_data == 'round_start':
        text_to_send = """<b>Start of Round</b>

Increase Round Counter by 1.
If > 5: Each adventurer gains 1 Overfatigue <b>AND</b> takes 1 true dmg for each overfatigue in the CD track"""
        context.user_data['unit_statuses'] = []
        text_to_send += "\n\n<b>Adventurer 1</b>\nDoes the Adventurer have any Status Dice?"
        reply_markup_to_send = create_status_keyboard('adv', 1)
    
    elif callback_data == 'round_end':
        text_to_send = """<b>End of Round</b>
        
• Resolve all 'End of Round' effects
• Determine if encounter is complete
• The party may retreat"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Start New Combat Round", callback_data='round_start')]])

    # --- STATUS HANDLING ---
    elif '_status_select_' in callback_data:
        prefix = parts[0].split('_')[0]
        status = parts[0].split('_')[3]
        turn = int(parts[1])
        desc = get_status_description(status)
        context.user_data.setdefault('unit_statuses', []).append(status)
        note = "\n<b>Bane status die</b>: Unit is dealt 1 true damage now" if status == "bane" else ""
        text_to_send = f"""Added {status}
{note}

Select more statuses or "All statuses selected/No statuses":"""
        reply_markup_to_send = create_status_keyboard(prefix, turn)

    elif '_status_done' in callback_data:
        prefix = parts[0].split('_')[0]
        turn = int(parts[1])
        statuses = context.user_data.get('unit_statuses', [])
        status_text = f"Active Statuses: {', '.join(statuses)}" if statuses else ""
        
        if prefix == 'adv':
            text_to_send = f"""<b>Adventurer {turn}</b>

{status_text}

• Trigger other "start of turn" abilities if pertinent
• Recover dice from Cooldown Track equal to Cooldown stat:
   - Skill dice: place them in the current slots in attribute rows
   - Fatigue: light fatigue is discarded; overfatigue is moved to the end of CD track
   - Status: discard the die
• Select an action"""
            if 'daze' in statuses: text_to_send += "\n\n<b>DAZE</b>: You are restricted to Move OR Engage."
            reply_markup_to_send = create_adventurer_action_keyboard(0, False, turn, active_statuses=statuses)
        else:
            has_fear = 'fear' in statuses
            if has_fear:
                text_to_send = f"<b>{prefix.capitalize()} Turn {turn}</b>\n{status_text}\n\n<b>FEAR</b>: non-Combat skills are ignored."
                reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Next Phase", callback_data=f'{prefix}_phase2_menu/{turn}')]])
            else:
                text_to_send = f"<b>{prefix.capitalize()} Turn {turn} - Start Phase</b>{status_text}\n\nDoes the unit have any of these keywords?"
                reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p1', turn)

    # --- ADVENTURER TURN ---
    elif callback_data == 'adv_action_menu':
        text_to_send = f"""<b>Adventurer {adv_turn_count}</b>[A]: 

• Trigger "start of turn" abilities if pertinent
• Recover dice from Cooldown Track equal to Cooldown stat:
   - Skill dice: place them in the current slots in attribute rows
   - Fatigue: light fatigue is discarded; overfatigue is moved to the end of CD track
   - Status: discard the die
• Select an action"""
        statuses = context.user_data.get('unit_statuses', [])
        reply_markup_to_send = create_adventurer_action_keyboard(move_count, engaged_this_turn, adv_turn_count, active_statuses=statuses)
    
    elif callback_data == 'adv_move':
        text_to_send = f"""<i>Adventurer {adv_turn_count}</i> - <b>Move Action {int(parts[1])}</b>

Move to adjacent hexes up to your Stamina value.
Movement can only be interrupted by abilities or events, not by other actions.
[Delve only] Movement can trigger Delve Exploration.
        
What action do you want to do next?"""
        statuses = context.user_data.get('unit_statuses', [])
        reply_markup_to_send = create_adventurer_action_keyboard(int(parts[1]), parts[2]=='True', int(parts[3]), active_statuses=statuses)
    
    elif callback_data in ['adv_engage_first', 'adv_engage_cost']:
        move_count = int(parts[2]) if 'cost' in callback_data else int(parts[1])
        turn = int(parts[3]) if 'cost' in callback_data else int(parts[2])
        statuses = context.user_data.get('unit_statuses', [])
        blind_txt = "\n<b>BLIND</b>: All units are opposing units. When engaging, it targets only the strongest adjacent unit" if 'blind' in statuses else ""
        fear_txt = "\n<b>FEAR</b>: All non-Combat skills are ignored (not apply to dice in CD track or active slots)" if 'fear' in statuses else ""
        context.user_data['all_targets_log'] = [] 
        text_to_send = f"""<i>Adventurer {turn}</i> - <b>Engage action</b>
{blind_txt}{fear_txt}

• Choose your battle form
• Select 1 target (or more if an ability specifies that) per engage, in sight and in range
• Gather a number of dice equal to your Stamina <b>OR</b> Magicka stat (see skill line's reference sheet) [free Combat dice do not count towards this limit]
• May trigger weapon abilities if they match current Battle Form
• Roll dice and apply results

Who is the target of the attack?"""
        reply_markup_to_send = create_reaction_type_keyboard('adv', turn, move_count)
    
    elif callback_data == 'adv_engage_next':
        text_to_send = f"""<i>Adventurer {int(parts[2])}</i> - Select the difficulty level for the fatigue cost to <b>Engage</b> again."""
        reply_markup_to_send = create_engage_difficulty_keyboard(int(parts[1]), int(parts[2]))
    
    elif callback_data == 'adv_ability':
        text_to_send = f"""<i>Adventurer {int(parts[3])}</i> -  <b>Class ability action</b>

Spend the required tenacity to activate a Class ability from you Class sheet

What action do you want to do next?"""
        statuses = context.user_data.get('unit_statuses', [])
        reply_markup_to_send = create_adventurer_action_keyboard(int(parts[1]), parts[2]=='True', int(parts[3]), active_statuses=statuses)
        
    elif callback_data == 'adv_explore':
        text_to_send = f"""<i>Adventurer {int(parts[3])}</i> - <b>Explore action<b>
<b>Explore blocks any Move action!</b> 

Select an explorable hex <i>within range</i> and <i>in sight</i> and trigger Delve Exploration.

What action do you want to do next?"""
        statuses = context.user_data.get('unit_statuses', [])
        reply_markup_to_send = create_adventurer_action_keyboard(3, parts[2]=='True', int(parts[3]), active_statuses=statuses)

    elif callback_data == 'turn_adventurer_complete':
        turn = int(parts[1])
        context.user_data['unit_statuses'] = [] 
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton(f"Next Adventurer ({turn+1})", callback_data=f'adv_status_check/{turn+1}')], [InlineKeyboardButton("Companions", callback_data='comp_check/1')]])
        text_to_send = f"""<i>Adventurer {turn}</i> - End of Turn
        
Trigger abilities with "End of Turn " timing.

Ready for the next Adventurer or Companion turns."""
    
    elif callback_data.startswith('adv_status_check'):
        turn = int(parts[1])
        context.user_data['unit_statuses'] = []
        text_to_send = f"<b>Adventurer {turn}</b>\n\nDoes the Adventurer have any Status Dice?"
        reply_markup_to_send = create_status_keyboard('adv', turn)

    # --- COMPANION / ENEMY PHASES ---
    
    # 1. Start Phase
    elif callback_data in ['comp_phase1_menu', 'enemy_phase1_menu']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        context.user_data['current_phase_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'
        
        text_to_send = f"<b>{current_unit} {turn}</b>\n\nDoes the unit have any of these keywords?"
        reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p1', turn)

    # 2. Movement Phase
    elif callback_data in ['comp_phase2_menu', 'enemy_phase2_menu']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        log = format_log(context.user_data.get('current_phase_log', []))
        context.user_data['current_phase_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy' 
        
        statuses = context.user_data.get('unit_statuses', [])
        daze_txt = "\n<b>DAZE</b>: Unit cannot roll die AND move in the same turn." if 'daze' in statuses else ""
        
        if 'fear' in statuses:
             text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Movement</b>
             
{log}{daze_txt}
<b>FEAR</b>: Unit's non-Combat skills are ignored"""
             reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Next", callback_data=f'{prefix}_move_text/{turn}')]])
        else:
             text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Movement</b>
             
{log}{daze_txt}

Does the unit have one of these keywords?"""
             reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p2', turn)

    # 3. Move Text
    elif callback_data in ['comp_move_text', 'enemy_move_text']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        log = format_log(context.user_data.get('current_phase_log', []))
        context.user_data['current_phase_log'] = [] 
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'
        
        move_desc = "The Companion may move up to 0-2 steps." if prefix == 'comp' else """• Determine a destination hex where at least 1 targetable (all hexes in between must be unoccupied)
    - If multiple destinations possible, it moves towards the closest unit (even if untargettable)
    - If multiple units possible, it moves towards the one in order of priority
• Move the unit 2 hexes to that destination hex, or as close as possible"""
        text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Movement</b>

{log}

{move_desc}

Does the unit Engage?"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Yes", callback_data=f'{prefix}_phase4_menu/{turn}')],[InlineKeyboardButton("No", callback_data=f'turn_{prefix}_complete/{turn}')]])

    # 4. Target Phase
    elif callback_data in ['comp_phase4_menu', 'enemy_phase4_menu']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        context.user_data['current_phase_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'
        statuses = context.user_data.get('unit_statuses', [])
        blind_txt = "\n<b>BLIND</b>: This unit considers all units to be opposing units. If this unit engages, it can only target the strongest adjacent unit." if 'blind' in statuses else ""
        text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Targeting</b>
{blind_txt}

Does this unit have one of these keywords?"""
        reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p4', turn)

    # 5. Roll Phase
    elif callback_data in ['comp_phase5_menu', 'enemy_phase5_menu']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        log = format_log(context.user_data.get('current_phase_log', []))
        context.user_data['current_phase_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'
        text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Targeting</b>
{log}

Refer to the companion's range and target icons to choose a unit in sight and range to target.
Priority icons are ignored.

Does the {current_unit} have one of the following keywords?""" if prefix == 'comp' else f"""<i>{current_unit} {turn}</i> - <b>Targeting</b>
{log}

Target units up to enemy's target value within its range and in sight, in the order of its priority icon.

Does the {current_unit} have one of the following keywords?"""
        reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p5', turn)

    # 6. Companion/Enemy Reaction Phase (P5 -> P6)
    elif callback_data == 'comp_phase6_menu' or callback_data == 'enemy_phase6_menu':
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        log = format_log(context.user_data.get('current_phase_log', []))
        context.user_data['current_phase_log'] = []
        context.user_data['all_targets_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'
        
        statuses = context.user_data.get('unit_statuses', [])
        maim_txt = "\n<b>MAIM</b>: Active." if 'maim' in statuses else ""
        stealth_txt = "\n⚠️ <b>STEALTH</b>: Active." if 'stealth' in statuses else ""
        
        text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Rolling</b>
{log}{maim_txt}{stealth_txt}

Collect Enemy Combat dice equal to the {current_unit} Combat Stat and roll them.

Select First Target:"""
        reply_markup_to_send = create_reaction_type_keyboard(prefix, turn)

    # --- REACTION LOOP ---
    elif callback_data.endswith('_reaction_init'):
        prefix = parts[0].split('_')[0]
        turn = int(parts[1])
        log = format_log(context.user_data.get('current_phase_log', []))
        context.user_data['current_phase_log'] = []
        context.user_data['all_targets_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'

        statuses = context.user_data.get('unit_statuses', [])
        maim_txt = "\n<b>MAIM</b>: Active." if 'maim' in statuses else ""
        stealth_txt = "\n<b>STEALTH</b>: Active." if 'stealth' in statuses else ""
        text_to_send = f"""<i>{current_unit} {turn}</i> - <b>Rolling</b>
{log}{maim_txt}{stealth_txt}

Collect Enemy Combat dice equal to the {current_unit} Combat Stat and roll them.

Select First Target:"""
        reply_markup_to_send = create_reaction_type_keyboard(prefix, turn)

    elif '_react_type_' in callback_data:
        prefix = parts[0].split('_')[0]
        target_type = parts[0].split('_')[3]
        turn = int(parts[1])
        move_count = int(parts[2]) if len(parts) > 2 else 0
        
        if target_type == 'player':
            context.user_data.setdefault('all_targets_log', []).append("Target: Adventurer")
            text_to_send = "Target added (Adventurer).\n\nDo you want to add another target?"
            reply_markup_to_send = create_reaction_type_keyboard(prefix, turn, move_count)
        else:
            context.user_data['current_target_kw'] = []
            lbl = "Enemy" if prefix in ['adv', 'comp'] else "Companion"
            text_to_send = f"Select {lbl}'s Reaction Keywords:"
            reply_markup_to_send = create_reaction_keyword_keyboard(prefix, turn, move_count)

    elif '_react_kw_' in callback_data:
        if 'native_province' in callback_data:
            prefix = parts[0].split('_')[0]
            province = parts[1]
            turn = int(parts[2])
            move_count = int(parts[3]) if len(parts) > 3 else 0
            desc = get_keyword_description("native", province)
            context.user_data.setdefault('current_target_kw', []).append(desc)
            text_to_send = f"""Added {desc}\nSelect more or "All keywords selected/No keywords":"""
            reply_markup_to_send = create_reaction_keyword_keyboard(prefix, turn, move_count)
        else:
            prefix = parts[0].split('_')[0]
            keyword = parts[0].split('_')[3]
            turn = int(parts[1])
            move_count = int(parts[2]) if len(parts) > 2 else 0
            
            if keyword == 'native':
                text_to_send = "<i>Native</i> Keyword\n\nWhich province are you currently in?"
                reply_markup_to_send = create_native_province_keyboard(f'{prefix}_react_kw', f"{turn}/{move_count}")
            else:
                desc = get_keyword_description(keyword)
                context.user_data.setdefault('current_target_kw', []).append(desc)
                text_to_send = f"""Added {desc}\nSelect more or "All keywords selected/No keywords":"""
                reply_markup_to_send = create_reaction_keyword_keyboard(prefix, turn, move_count)

    elif '_react_target_done' in callback_data:
        prefix = parts[0].split('_')[0]
        turn = int(parts[1])
        move_count = int(parts[2]) if len(parts) > 2 else 0
        kws = context.user_data.get('current_target_kw', [])
        unit_label = "Enemy" if prefix in ['adv', 'comp'] else "Companion"
        entry = f"Target ({unit_label}):\n" + "\n".join([f"  - {k}" for k in kws]) if kws else f"Target ({unit_label}): No keywords."
        context.user_data.setdefault('all_targets_log', []).append(entry)
        context.user_data['current_target_kw'] = []
        text_to_send = "Target saved.\n\nDo you want to add another target?"
        reply_markup_to_send = create_reaction_type_keyboard(prefix, turn, move_count)

    elif '_react_finish' in callback_data:
        prefix = parts[0].split('_')[0]
        turn = int(parts[1])
        move_count = int(parts[2]) if len(parts) > 2 else 0
        all_targets = context.user_data.get('all_targets_log', [])
        summary = "\n\n".join(all_targets) if all_targets else "No targets."
        text_to_send = f"""<i>Adventurer {turn}</i> - <b>Units Reactions</b>

{summary}

What action do you want to do next?"""
        
        statuses = context.user_data.get('unit_statuses', [])
        
        if prefix == 'adv':
            reply_markup_to_send = create_adventurer_action_keyboard(move_count, True, turn, active_statuses=statuses)
        elif prefix == 'comp':
            text_to_send += "\n\nProceed to End of Turn phase."
            reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Next", callback_data=f'{prefix}_phase7_menu/{turn}')]])
        elif prefix == 'enemy':
            text_to_send += "\n\nProceed to End of Turn phase."
            reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Next", callback_data=f'{prefix}_phase7_menu/{turn}')]])

    # --- PHASE 7 (END TURN KEYWORDS) ---
    elif callback_data in ['comp_phase7_menu', 'enemy_phase7_menu']:
        prefix = 'comp' if 'comp' in callback_data else 'enemy'
        turn = comp_turn_count if prefix == 'comp' else enemy_turn_count
        context.user_data['current_phase_log'] = []
        current_unit = 'Companion' if prefix == 'comp' else 'Enemy'

        text_to_send = f"<i>{current_unit} {turn}</i> - <b>End Phase</b>**\n\nDoes the unit have one of these keywords?"
        reply_markup_to_send = create_unit_phase_keyboard(prefix, 'p7', turn)

    # --- GENERIC PHASE HANDLER ---
    elif '_kw_' in callback_data and 'react' not in callback_data:
        if 'native_province' in callback_data:
            sub = parts[0].split('_')
            prefix, phase_code = sub[0], sub[2]
            province = parts[1]
            turn = int(parts[2])
            desc = get_keyword_description("native", province)
            context.user_data.setdefault('current_phase_log', []).append(desc)
            text_to_send = f"""Added {desc}\nSelect more or "All keywords selected/No keywords":"""
            reply_markup_to_send = create_unit_phase_keyboard(prefix, phase_code, turn)
        else:
            sub = parts[0].split('_')
            prefix, phase_code, keyword = sub[0], sub[2], sub[3]
            turn = int(parts[1])
            if keyword == 'native':
                text_to_send = "Which province?"
                reply_markup_to_send = create_native_province_keyboard(f'{prefix}_kw_{phase_code}', str(turn))
            else:
                desc = get_keyword_description(keyword)
                context.user_data.setdefault('current_phase_log', []).append(desc)
                text_to_send = f"""Added {desc}\nSelect more or "All keywords selected/No keywords":"""
                reply_markup_to_send = create_unit_phase_keyboard(prefix, phase_code, turn)

    # --- FLOW HELPERS ---
    elif callback_data == 'comp_check':
        text_to_send = "Do you control any Companions?"
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Yes", callback_data='comp_status_check/1')], [InlineKeyboardButton("No", callback_data='enemy_check/1')]])
    elif callback_data == 'enemy_check':
        text_to_send = "Are there any Enemies remaining?"
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Yes", callback_data='enemy_status_check/1')], [InlineKeyboardButton("No", callback_data='round_end')]])
    
    elif callback_data.startswith(('comp_status_check', 'enemy_status_check')):
        prefix = parts[0].split('_')[0]
        turn = int(parts[1])
        context.user_data['unit_statuses'] = []
        text_to_send = f"<b>{prefix.capitalize()} Turn {turn}</b>: Does the unit have any Status Dice?"
        reply_markup_to_send = create_status_keyboard(prefix, turn)

    elif callback_data == 'turn_comp_complete':
        turn = int(parts[1])
        log = format_log(context.user_data.get('current_phase_log', []))
        text_to_send = f"""<i>Companion Turn {turn}</i> - <b>End of Turn</b>
{log}

Trigger any "End of Turn" ability"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton(f"Next Companion ({turn+1})", callback_data=f'comp_status_check/{turn+1}')], [InlineKeyboardButton("No more Companions", callback_data='enemy_check/1')]])
    
    elif callback_data == 'turn_enemy_complete':
        turn = int(parts[1])
        log = format_log(context.user_data.get('current_phase_log', []))
        text_to_send = f"""<i>Companion Turn {turn}</i> - <b>End of Turn</b>
{log}

Trigger any "End of Turn" ability"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton(f"Next Enemy ({turn+1})", callback_data=f'enemy_status_check/{turn+1}')], [InlineKeyboardButton("No more Enemies", callback_data='round_end')]])

    # =========================================================================
    # === GAME PHASE LOGIC ===
    # =========================================================================

    elif callback_data == 'day_1':
        text_to_send = f"""<b>TOWN PHASE</b>

1 Resolve the town effect (if triggered now).
2.1 Draw common and legendary items equal to the shop values.
2.2 Draw the specified number to skill line tokens.
3 Eventually complete side quests.

Which location do you want to choose first?"""
        reply_markup_to_send = create_town_action_keyboard(False, state_str=initial_standard_state_string)

    elif callback_data == 'day_2_12':
        text_to_send = """<b>OVERLAND PHASE</b>

• Move the party token:
\t- up to your overland movement limit for free;
\t- additional hexes (up to overland limit) for 1 light fatigue each player for each hex

In what hex did your movement end up?"""
        base_eod_state = f"non_peaceful"
        reply_markup_to_send = InlineKeyboardMarkup([
            [InlineKeyboardButton("Quest Hex", callback_data=f'loc_quest/{base_eod_state}')],
            [InlineKeyboardButton("Town Hex", callback_data='loc_town')],
            [InlineKeyboardButton("Peaceful Hex", callback_data='loc_peaceful/peaceful')],
            [InlineKeyboardButton("Conflict Hex", callback_data=f'loc_conflict/{base_eod_state}')],
            [InlineKeyboardButton("Unstable Hex", callback_data='loc_unstable')],
            [InlineKeyboardButton("Empty Hex", callback_data='loc_empty')]
        ])
    
    elif callback_data == 'day_over_12':
        text_to_send = """You failed your quest."""
        reply_markup_to_send = None

    # --- LOCATIONS ---
    elif callback_data == 'loc_town':
        new_state_string = initial_standard_state_string
        text_to_send = f"""<b>TOWN PHASE</b>

1 Resolve the town effect (if triggered now).
2.1 Draw common and legendary items equal to the shop values.
2.2 Draw the specified number to skill line tokens.
3 Eventually complete side quests.

Which location do you want to choose first?"""
        reply_markup_to_send = create_town_action_keyboard(False, state_str=new_state_string)

    elif callback_data.startswith('loc_quest'):
        text_to_send = """<b>QUEST HEX</b>
        
Check Province Gazetteer or side quest card for details. Once resolved, click to proceed to the Reward Phase."""
        reward_btn_callback = f'reward_standard/non_peaceful'
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data=reward_btn_callback)]])

    elif callback_data.startswith('loc_peaceful'):
        text_to_send = """<b>PEACEFUL HEX</b>
        
Draw a peaceful encounter card and resolve it.
Remember to set the card aside once resolved"""
        reward_btn_callback = f'reward_standard/peaceful'
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data=reward_btn_callback)]])
        
    elif callback_data.startswith('loc_conflict'):
        text_to_send = """<b>CONFLICT HEX</b>
        
Draw a conflict encounter card and resolve it"""
        reward_btn_callback = f'reward_standard/non_peaceful'
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data=reward_btn_callback)]])
        
    elif callback_data == 'loc_unstable':
        text_to_send = """<b>UNSTABLE HEX</b>

Roll the <i>Unstable Encounter Die</i> and select the result below:"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Peaceful", callback_data='roll_peaceful'), InlineKeyboardButton("Conflict", callback_data='roll_conflict'), InlineKeyboardButton("Town", callback_data='roll_town')]])
    
    elif callback_data == 'loc_empty':
        text_to_send = """<b>EMPTY HEX</b> ⬜
        
Nothing happens"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data='reward_non_encounter')]])

    # --- ROLLS ---
    elif callback_data == 'roll_peaceful':
        text_to_send = """<b>UNSTABLE PEACEFUL ENCOUNTER</b>
        
Draw a peaceful encounter card and resolve it.
<b>REMEMBER</b>: You must resolve any unstable choice on the card, if present.
Remember to set the card aside once resolved"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data='reward_unstable_encounter/peaceful')]])

    elif callback_data == 'roll_conflict':
        text_to_send = """<b>UNSTABLE CONFLICT ENCOUNTER</b>
        
Draw a conflict encounter card and resolve it.
<b>REMEMBER</b>: You must resolve any unstable choice on the card, if present"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Go to Reward Phase", callback_data='reward_unstable_encounter/non_peaceful')]])

    elif callback_data == 'roll_town':
        new_state_string = initial_caravan_state_string
        text_to_send = f"""<b>UNSTABLE TOWN: CARAVAN </b>

1 Resolve the town effect (if triggered now).
2.1 Draw common and legendary items equal to the shop values.
2.2 Draw the specified number to skill line tokens.
3 Eventually complete side quests.

Which location do you want to choose first?"""
        reply_markup_to_send = create_town_action_keyboard(False, state_str=new_state_string)

    # --- TOWN ACTIONS ---
    elif callback_data.startswith('action_town_') and 'overland' not in callback_data:
        action_descriptions = {
            'action_town_shop': "<b>Shop</b>\nTake 1 item from all the available ones.",
            'action_town_trainer': "<b>Trainer</b>\nAdd 1 available skill line.",
            'action_town_inn': "<b>Inn</b>\nHeal to max HP; remove all fatigue and status dice from CD track; recover all drained and exhaused skill dice.",
            'action_town_quest': "<b>Quest Board</b>\nDraw 2 side quests; take 0 or 1 of them; discard unchosen ones.",
            'action_town_guild': "<b>Guild Kiosk</b>\nUse guild action from guild card.",
            'action_town_square': "<b>Town Square</b>\nTrigger the Town square ability.",
            'action_town_alchemy': "<b>Alchemy Station</b>\nRefresh 1 experded potion."
        }
        
        # Determine Logic Variables from parsed parts (Global Init)
        next_ac = current_action_count + 1
        next_sq = 'used' if callback_data == 'action_town_square' else square_state
        town_state = f"{next_sq}/{next_ac}/{town_type}/{encounter_type}"
        
        q_prompt = "Second location?" if next_ac == 1 else "More actions?" if next_ac >= 2 else "First location?"
        
        text_to_send = f"{action_descriptions.get(callback_data, 'Action')}\n\n{q_prompt}"
        if next_ac >= 2: reply_markup_to_send = create_yes_no_keyboard(town_state)
        else: reply_markup_to_send = create_town_action_keyboard(next_sq == 'used', state_str=town_state)

    elif callback_data == 'town_action_more_yes':
        # Reuse extracted parts: square_state, current_action_count, etc.
        text_to_send = f"Action #{current_action_count+1}\n\nWhich location?"
        reply_markup_to_send = create_town_action_keyboard(square_state == 'used', state_str=f"{square_state}/{current_action_count}/{town_type}/{encounter_type}")

    elif callback_data == 'town_action_more_no':
        text_to_send = "Town Phase Complete."
        cb = 'reward_town_caravan' if town_type == 'caravan' else 'reward_non_encounter'
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Reward Phase", callback_data=cb)]])

    # --- REWARD & XP ---
    elif callback_data.startswith('reward_standard'):
        eod_type = parts[1]
        text_to_send = f"""• Gain XPs & other rewards from the encounter. The party leader notes them on the XP Dial, then every player notes them on their mat (keep in mind if extra than 3).
• (Skyshard XPs are gained even if the encounter is unsuccessful <b>only if</b> the Delve objective is "Uncover")
• Gain bonus XPs (don't note them on the XP Dial)
• Gain eventual rewards (cards or side quests in towns)
• Note down special achievements gained
• Untrain skill lines completely or singular skill dice or stats. No XP restored this way. Combat, Health and Stamina cannot be untrained completely, Magicka can.

Do you wish to spend XPs now?"""
        reply_markup_to_send = create_xp_spend_yes_no_keyboard(eod_type)

    elif callback_data.startswith('reward_unstable_encounter'):
        eod_type = parts[1]
        text_to_send = f"""• Gain XPs & other rewards from the encounter. The party leader notes them on the XP Dial, then every player notes them on their mat (keep in mind if extra than 3).
• (Skyshard XPs are gained even if the encounter is unsuccessful <b>only if</b> the Delve objective is "Uncover")
• Gain bonus XPs (don't note them on the XP Dial)
• Gain eventual rewards (cards or side quests in towns)
• Gain 2 tenacity
• Note down special achievements gained
• Untrain skill lines completely or singular skill dice or stats. No XP restored this way. Combat, Health and Stamina cannot be untrained completely, Magicka can.

Do you wish to spend XPs now?"""
        reply_markup_to_send = create_xp_spend_yes_no_keyboard(eod_type)

    elif callback_data.startswith('reward_non_encounter') or callback_data == 'reward_town_caravan':
        eod_type = 'non_peaceful'
        extra_text = "• Gain 2 tenacity\n" if callback_data == 'reward_town_caravan' else ""
        text_to_send = f"""• Gain eventual rewards (cards or side quests in towns)
{extra_text}• Note down special achievements gained
• Untrain skill lines completely or singular skill dice or stats. No XP restored this way. Combat, Health and Stamina cannot be untrained completely, Magicka can.

Do you wish to spend XPs now?"""
        reply_markup_to_send = create_xp_spend_yes_no_keyboard(eod_type)

    elif callback_data == 'xp_spend_yes':
        text_to_send = "Choose Stat."
        reply_markup_to_send = create_xp_options_keyboard(parts[1])

    elif callback_data == 'xp_spend_no':
        text_to_send = """If you have unspent XPs exceeding 3, you <b>MUST</b> convert them to Tenacity, until you reach 3 XPs stored.
Track eventual quest progresses in the campaign journal"""
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("End of Day", callback_data=f'end_of_day_start/{parts[1]}')]])

    elif callback_data.startswith('xp_use_'):
        action = parts[0].split('_')[-1]
        if action == 'attribute':
            txt = "Spend the required XP (see 1st empty column) to add a stat token or a skill line.\nYou must have that skill line trained."
        elif action == 'cooldown':
            txt = "Spend the required XP to increase the cooldown stat."
        elif action == 'tenacity':
            txt = "Convert XPs in Tenacity."
        else:
            txt = f"XP Spent: {action}"
        
        text_to_send = f"{txt}\n\nSpend more?"
        reply_markup_to_send = create_xp_spend_yes_no_keyboard(parts[1])

    # --- END OF DAY ---
    elif callback_data == 'end_of_day_start':
        eod_type = parts[1] if len(parts) > 1 else 'non_peaceful'
        text_to_send = "<b>END OF DAY PHASE</b>\n\nWhat difficulty level is being played?"
        reply_markup_to_send = InlineKeyboardMarkup([[InlineKeyboardButton("Apprentice", callback_data=f'eod_apprentice/{eod_type}'), InlineKeyboardButton("Adept", callback_data=f'eod_adept/{eod_type}'), InlineKeyboardButton("Expert", callback_data=f'eod_expert/{eod_type}')]])

    elif callback_data.startswith('eod_'):
        difficulty = parts[0].split('_')[-1]
        is_peaceful = (parts[1] == 'peaceful')
        
        base_steps = "• Collect the Peaceful Encounter card and activate province effects, referring to the icons at the bottom of the card (no icon is explained in the gazetteer; 2 icons, both must be resolved). Then discard the card." if is_peaceful else "• Draw a Peaceful Encounter card and activate province effects, referring to the icons at the bottom of the card (no icon is explained in the gazetteer; 2 icons, both must be resolved). Then cycle the card."
        heal = "2 HP" if difficulty == 'apprentice' else "1 HP"
        
        discard_block = ""
        if difficulty == 'expert':
            discard_block = """\nVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV
<b>YOU MUST DISCARD AN ITEM TO DO THE NEXT TWO STEPS</b>
<i>If it is a food item, you can resolve the item's effect before discarding it</i>"""
            end_discard_block = "\n^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^"
        else:
            discard_block = ""
            end_discard_block = ""

        text_to_send = f"""{base_steps}{discard_block}
• Heal for {heal}
• Remove 2 dice from cooldown track{end_discard_block}

• Trade cards with other players
• Trigger "<i>End of Day</i>" effects

Proceed with a new day."""
        reply_markup_to_send = None

    if text_to_send:
        await query.edit_message_text(text=text_to_send, reply_markup=reply_markup_to_send, parse_mode=constants.ParseMode.HTML)

# --- Main ---
if __name__ == "__main__":
    # Start the keep-alive server in a separate thread
    keep_alive()

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("gamephase", gamephase))
    app.add_handler(CommandHandler("battleround", battleround))
    app.add_handler(CallbackQueryHandler(button_handler))
    
    print("Bot is running...")
    # allowed_updates is optional but good practice to avoid conflict
    app.run_polling(allowed_updates=Update.ALL_TYPES)
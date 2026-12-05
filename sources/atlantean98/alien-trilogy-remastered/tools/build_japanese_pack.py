"""Write languages/ja.txt, the Japanese language pack, from the translations below.

The pack is an ordinary language pack (decompilation/cpp/ExplorerLanguage.h). The game draws Japanese with a Windows
font (MS Gothic, else Yu Gothic), so it needs no font of its own. Lines not translated here stay English.

Usage: python tools/build_japanese_pack.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "languages" / "ja.txt"

LEVELS = {
    "Entrance": "入口", "Outer Complex": "外部施設", "Recreation Rooms": "娯楽室", "Medical Lab": "医療研究室",
    "Medical Laboratory": "医療研究室", "Garage": "ガレージ", "Atmosphere Processor": "大気処理施設",
    "Atmosphere Basement": "大気処理施設 地下", "Atmosphere Sub-level": "大気処理施設 下層",
    "Atmosphere Sub-Basement": "大気処理施設 地下", "Queen's Lair": "クイーンの巣", "Queen's lair": "クイーンの巣",
    "Queens lair": "クイーンの巣", "Queen's Lair 1": "クイーンの巣 1", "Queen's Lair 2": "クイーンの巣 2", "Queen's Lair 3": "クイーンの巣 3",
    "Ammunition Dump": "弾薬庫", "Ammunition Dump 1": "弾薬庫 1", "Ammunition Dump 2": "弾薬庫 2", "Ammunition Dump 3": "弾薬庫 3",
    "Security Catwalks": "警備用通路", "Living Quarters": "居住区", "Living Area": "居住区", "Canteen": "食堂",
    "Meeting Tower": "集会塔", "Leadworks": "鉛精錬所", "Mining and Smelting": "採掘・精錬所", "Furnace Controls": "溶鉱炉制御室",
    "Lead Mould": "鉛の鋳型", "Tunnels and Ducts": "トンネルとダクト", "Tunnels and Ducts 1": "トンネルとダクト 1",
    "Tunnels and Ducts 2": "トンネルとダクト 2", "Tunnels": "トンネル", "Tunnels.": "トンネル",
    "Canyons and Catacombs": "峡谷と地下墓地", "Secrets": "隠し部屋", "Drop Lifts": "降下リフト", "Droplifts": "降下リフト",
    "Egg Chambers": "卵の間", "Inorganics 1": "無機物区画 1", "Inorganics 2": "無機物区画 2", "Pilot's Chamber": "操縦士の間",
    "Pilots chambers 1": "操縦士の間 1", "Pilots chambers 2": "操縦士の間 2", "Pilots chambers 3": "操縦士の間 3",
    "Pilots chambers 4": "操縦士の間 4", "Pilots chambers 5": "操縦士の間 5", "Inorganics": "無機物区画",
    "Drop lifts": "降下リフト", "Egg chambers": "卵の間", "Canyons and catacombs": "峡谷と地下墓地", "Lead mould": "鉛の鋳型",
    "Furnace controls": "溶鉱炉制御室", "Tunnels and ducts 1": "トンネルとダクト 1", "Tunnels and ducts 2": "トンネルとダクト 2",
    "Meeting tower": "集会塔", "Living quarters": "居住区", "Atmosphere basement": "大気処理施設 地下",
    "Security catwalks": "警備用通路", "Atmosphere processor": "大気処理施設", "Ammunition dump 3": "弾薬庫 3",
    "Ammunition dump 2": "弾薬庫 2", "Ammunition dump": "弾薬庫", "Med. lab": "医療研究室", "Recreation rooms": "娯楽室",
    "Outer complex": "外部施設",
}
ARENAS = {"Colony Hive": "コロニーの巣", "Foundry Lair": "鋳造所の巣", "Derelict Lair": "遺棄船の巣"}
DIFFICULTIES = {"Acid Reign": "酸の支配", "Raging Terror": "怒れる恐怖", "Xenomania": "ゼノマニア"}

UI = {
    # main menu
    "Continue": "つづける", "Continue from mission": "ミッションから再開", "with your saved equipment.": "（保存した装備で）",
    "Return to your current game.": "現在のゲームに戻ります。", "Resume Game": "ゲームに戻る", "Start": "はじめる",
    "Choose a difficulty and begin the solo campaign.": "難易度を選んで、一人用キャンペーンを始めます。",
    "Extermination": "殲滅作戦",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "エイリアン・ハンドラー部隊と共に、3つのコロニー任務でゼノモーフを狩ります。",
    "Survival": "サバイバル", "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "クラシック・サバイバルで敵の波を迎え撃つか、「クイーンの逆襲！」で5体のクイーンに挑みます。",
    "Custom Maps": "カスタムマップ", "Custom map support is planned for a future update.": "カスタムマップは今後のアップデートで対応予定です。",
    "Online Co-Op": "オンライン協力プレイ", "Online Co-op": "オンライン協力プレイ",
    "Host or join the full campaign or either Survival mode with a friend.": "友達とキャンペーンやサバイバルを一緒に遊びます（ホストまたは参加）。",
    "Load": "ロード", "Choose an end-of-mission save and restore your equipment and progress.": "ミッション終了時のセーブを選び、装備と進行状況を復元します。",
    "Options": "オプション", "Adjust graphics, display, audio, and controls.": "グラフィック、画面、サウンド、操作を設定します。",
    "Enter Password": "パスワード入力", "Enter an original level password or cheat code.": "オリジナル版のパスワードやチートコードを入力します。",
    "Stats": "記録", "Review campaign progress, Survival records, and achievements.": "キャンペーンの進行、サバイバルの記録、実績を確認します。",
    "Replays": "リプレイ", "Watch recorded gameplay and open its screenshots.": "録画したプレイを見たり、そのスクリーンショットを開きます。",
    "Exit": "終了", "Close Alien Trilogy and return to Windows.": "Alien Trilogy を終了して Windows に戻ります。",
    "F1: Options": "F1：オプション", "Arrow keys: select/change   Enter: confirm   Esc: back": "矢印キー：選択/変更   Enter：決定   Esc：戻る",
    # stats
    "Victory": "勝利", "Campaign missions cleared": "クリアしたミッション", "Perfect": "完璧", "Survival runs": "サバイバル回数",
    "Wins": "勝利数", "Survival kills": "サバイバル撃破数", "Deaths": "死亡数", "Ammo used": "使用弾数", "Minutes played": "プレイ時間（分）",
    "Best score": "最高スコア", "Best waves": "最高ウェーブ", "Achievements": "実績", "Points": "ポイント", "Saved replays": "保存したリプレイ",
    # extermination
    "Continue Extermination - Level": "殲滅作戦を再開 - レベル", "3: Queen's Lair": "3：クイーンの巣", "Play Extermination": "殲滅作戦をプレイ",
    "Load Extermination": "殲滅作戦をロード", "Back": "戻る", "Continue Extermination": "殲滅作戦を再開",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "コロニーの3つの区画を制圧し、乗員のIDタグを回収してクイーンを倒します。",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "到達した殲滅作戦のレベルから再開します（ストーリーや協力プレイとは別のセーブ）。",
    "Play the Extermination level saved in this slot.": "このスロットの殲滅作戦レベルをプレイします。",
    "Save this Extermination level to this slot (you restart it from its beginning).": "このレベルをこのスロットに保存します（最初からやり直しになります）。",
    "Save this Extermination level to one of Extermination's own slots.": "このレベルを殲滅作戦用のスロットに保存します。",
    "Load a level from Extermination's own save slots.": "殲滅作戦用のスロットからレベルをロードします。",
    "Play an Extermination level from one of its three save slots.": "3つのスロットのどれかから殲滅作戦レベルをプレイします。",
    "Extermination level": "殲滅作戦レベル", "saved to slot": "をスロットに保存",
    # replays and stats pages
    "Watch Replay": "リプレイを見る", "Screenshots": "スクリーンショット", "Older Replay": "前のリプレイ", "Newer Replay": "次のリプレイ",
    "Unlocked Achievements": "獲得した実績", "All Achievements": "すべての実績", "Survival Run History": "サバイバル履歴",
    "Previous achievement": "前の実績", "Next achievement": "次の実績", "No recorded gameplay yet.": "録画したプレイはまだありません。",
    "No achievements unlocked yet.": "獲得した実績はまだありません。", "points": "ポイント", "Unlocked": "獲得済み", "Locked": "未獲得",
    "/101 unlocked": "/101 獲得", "No Survival runs recorded.": "サバイバルの記録はまだありません。", "Run History": "プレイ履歴",
    "Previous run": "前の記録", "Next run": "次の記録", "Main menu": "メインメニュー",
    "Play the selected recorded mission or Survival run.": "選んだ録画を再生します。", "Open the screenshot folder for this replay.": "このリプレイのスクリーンショットフォルダを開きます。",
    "Select an older recording.": "前の録画を選びます。", "Select a more recent recording.": "次の録画を選びます。",
    "Browse the achievements you have earned.": "獲得した実績を見ます。", "Browse the full achievement list and its requirements.": "すべての実績と条件を見ます。",
    "Review kills, accuracy, waves, and score for each recorded run.": "各記録の撃破数、命中率、ウェーブ、スコアを見ます。",
    "View the previous achievement in this list.": "一覧の前の実績を表示します。", "View the next achievement in this list.": "一覧の次の実績を表示します。",
    "View an older Survival run.": "前のサバイバル記録を表示します。", "View a more recent Survival run.": "次のサバイバル記録を表示します。",
    "No screenshots for this replay yet.": "このリプレイのスクリーンショットはまだありません。", "Could not open the screenshots folder.": "スクリーンショットフォルダを開けませんでした。",
    "Replay data could not be played.": "リプレイを再生できませんでした。", "Replay recording stopped": "リプレイの録画を停止しました",
    # survival menu
    "Arena": "アリーナ", "Xeno Skulls": "ゼノスカル", "Play Classic Survival": "クラシック・サバイバル", "Play Queen's Revenge!": "クイーンの逆襲！",
    "Scoring Skulls": "スコア用スカル", "Fun Skulls": "お楽しみスカル", "ON": "オン", "OFF": "オフ", "No score": "スコアなし",
    "Survive ten waves and defeat the final Queen in the selected arena.": "選んだアリーナで10ウェーブを生き延び、最後のクイーンを倒します。",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "コロニーの巣、鋳造所の巣、遺棄船の巣から選びます。",
    "Start with all five weapons and defeat five Queens in one wave.": "全武器を持って始め、1ウェーブで5体のクイーンを倒します。",
    "Choose modifiers for your next Survival run.": "次のサバイバルのルール変更を選びます。", "Increase the challenge for a higher final score.": "難しくして最終スコアを上げます。",
    "Change the rules for fun and disable scoring for the run.": "遊び用にルールを変えます（スコアは記録されません）。",
    "Enabling any Fun Skull makes the run unscored.": "お楽しみスカルを使うとスコアは記録されません。",
    "Arena map unavailable": "アリーナの地図はありません", "White: start\nAmber: elevators": "白：スタート\n黄：エレベーター",
    "Missing arena files for": "アリーナのファイルがありません：", "Classic Survival": "クラシック・サバイバル", "Queen's Revenge!": "クイーンの逆襲！",
    "Campaign": "キャンペーン",
    # co-op
    "Host game": "ホストになる", "Host IP": "ホストのIP", "Paste invitation code": "招待コードを貼り付け", "Invitation code: pasted": "招待コード：貼り付け済み",
    "Join game": "参加する", "Difficulty": "難易度", "TCP port": "TCPポート", "Mode": "モード", "Mode: Campaign": "モード：キャンペーン",
    "Mode: Classic Survival": "モード：クラシック・サバイバル", "Mode: Queen's Revenge!": "モード：クイーンの逆襲！", "Start session": "セッション開始",
    "Copy invitation code": "招待コードをコピー", "Leave lobby": "ロビーを出る", "Ready - waiting": "準備完了 - 待機中", "Ready": "準備完了",
    "Scores": "スコア", "Exit to main menu": "メインメニューへ", "Return to co-op lobby": "ロビーに戻る", "Disconnect": "切断", "TEAM SCORE": "チームスコア",
    "Open a lobby using the selected mode and arena.": "選んだモードとアリーナでロビーを開きます。", "Choose the campaign or a Survival mode.": "キャンペーンかサバイバルを選びます。",
    "Enter the host's IP address before joining.": "参加する前にホストのIPアドレスを入力してください。",
    "Connect using the host's address, TCP port, and invitation code.": "ホストのアドレス、TCPポート、招待コードで接続します。",
    "Set the connection port. Both players must use the same port.": "接続ポートを設定します。二人とも同じポートにしてください。",
    "Start the selected mode once your teammate is ready.": "仲間の準備ができたら、選んだモードを始めます。",
    "Copy the session invitation to share with your teammate.": "仲間に送る招待をコピーします。",
    "Close your connection and return to the main menu.": "接続を閉じてメインメニューに戻ります。",
    "You are ready. The host can start the campaign.": "準備完了です。ホストが開始できます。", "Tell the host you are ready to play.": "準備ができたことをホストに伝えます。",
    "View the team's points, kills, and deaths.": "チームのポイント、撃破数、死亡数を見ます。",
    "Return to the lobby with your teammate after the campaign.": "キャンペーン後、仲間とロビーに戻ります。",
    "Leave the co-op session and return to the main menu.": "協力プレイを抜けてメインメニューに戻ります。",
    "The host advances after a pass or retries a failed mission.": "成功ならホストが先に進め、失敗なら再挑戦します。",
    "Paste the invitation code shared by the host.": "ホストから届いた招待コードを貼り付けます。",
    "Set the difficulty for the next hosted campaign.": "次にホストするキャンペーンの難易度を設定します。",
    "Type the host IPv4 address. Enter to finish.": "ホストのIPv4アドレスを入力。Enterで確定。", "Type TCP port (1-65535). Enter to finish.": "TCPポート（1-65535）を入力。Enterで確定。",
    "Unavailable during co-op": "協力プレイ中は使えません", "Cheats unavailable in co-op": "協力プレイではチートは使えません",
    "Cheats are disabled during online co-op.": "オンライン協力プレイ中はチートが無効です。",
    # pause menu and weapons
    "9mm Pistol": "9mmピストル", "Shotgun": "ショットガン", "Flamethrower": "火炎放射器", "Pulse Rifle": "パルスライフル", "Smart Gun": "スマートガン",
    "Smartgun": "スマートガン", "Pulse rifle": "パルスライフル", "Pistol": "ピストル", "9mm automatic": "9mm自動拳銃", "Batteries": "バッテリー",
    "Mission": "ミッション", "Save Game": "セーブ", "Load Game": "ロード", "Exit Game": "ゲーム終了", "Selected": "装備中", "Available": "使用可能",
    "Not available": "使用不可", "Ammunition": "弾薬", "Clips": "マガジン",
    "Inspect this weapon and equip it if you own it.": "武器を確認し、持っていれば装備します。",
    "Check available batteries and use one on a nearby compatible panel.": "バッテリーを確認し、近くの対応パネルに使います。",
    "Review mission objectives and the map if you have the Auto Mapper.": "ミッション目標と、オートマッパーがあれば地図を確認します。",
    "End the current session and return to the title screen.": "現在のゲームを終えてタイトル画面に戻ります。", "Return to the title screen.": "タイトル画面に戻ります。",
    "Open the confirmation to quit Alien Trilogy.": "Alien Trilogy を終了します。", "batteries available": "個のバッテリー", "Weapon not available": "その武器はありません",
    "You have not collected this weapon.": "この武器はまだ持っていません。",
    # results
    "Retry Mission": "ミッションに再挑戦", "Quit Game": "ゲーム終了", "Continue game": "つづける", "Save game": "セーブする",
    "MISSION ASSESSMENT": "ミッション評価", "Aliens": "エイリアン", "ENTER PASSWORD": "パスワード入力", "LEVEL PASSWORD": "パスワード",
    "MISSION COMPLETE": "ミッション成功", "MISSION FAILED": "ミッション失敗", "Required": "必要",
    "Continue to the mission result options.": "ミッション結果の選択に進みます。", "Reveal the full mission statistics.": "ミッションの全結果を表示します。",
    "Restart the failed mission from its entrance.": "失敗したミッションを最初からやり直します。", "Proceed to the next mission.": "次のミッションに進みます。",
    "Choose a slot for your mission progress and equipment.": "進行状況と装備を保存するスロットを選びます。",
    "Progress and carried loot saved.": "進行状況と装備をセーブしました。", "Enter": "決定",
    "Submit the entered level password or cheat code.": "入力したパスワードかチートコードを確定します。",
    "CHEATS ACTIVATED": "チート有効", "INVALID PASSWORD": "パスワードが違います",
    "Progress not saved": "未セーブ", "Continue without saving": "セーブせずにつづける",
    "Your progress is not saved. Quitting before your next save loses this mission.": "進行状況はセーブされていません。次にセーブする前にやめると、このミッションはやり直しです。",
    # cheats
    "Player indestructible: On": "無敵：オン", "Player indestructible: Off": "無敵：オフ", "Unlimited ammunition: On": "弾薬無限：オン",
    "Unlimited ammunition: Off": "弾薬無限：オフ", "Gimme weapons": "全武器", "Starting level": "開始レベル", "Player indestructible": "無敵",
    "Toggle protection from damage.": "ダメージを受けなくします。", "Unlimited ammunition": "弾薬無限", "Toggle unlimited ammunition.": "弾薬を無限にします。",
    "Grant all weapons.": "すべての武器を手に入れます。", "Choose which mission a new campaign starts on.": "新しいキャンペーンを始めるミッションを選びます。",
    "Manage the cheats unlocked by password.": "パスワードで解放したチートを管理します。",
    # options
    "SFX and music": "効果音と音楽", "Controls": "操作設定", "Camera Sway": "カメラの揺れ", "Graphics": "グラフィック", "Credits": "クレジット",
    "Language": "言語", "Cheats": "チート", "Volume": "音量", "Difficulty (Locked)": "難易度（固定）", "Camera Sway: On": "カメラの揺れ：オン",
    "Camera Sway: Off": "カメラの揺れ：オフ", "Choose the language the game is shown in. Language packs go in the languages folder.": "ゲームの表示言語を選びます。言語パックは languages フォルダに入れます。",
    "Adjust sound effects, music, and headphone audio.": "効果音、音楽、ヘッドホン音声を設定します。", "Set keyboard, mouse, and controller inputs.": "キーボード、マウス、コントローラーを設定します。",
    "Choose the default difficulty for a new campaign.": "新しいキャンペーンの難易度を選びます。", "Toggle camera and weapon movement while walking or running.": "歩行中や走行中のカメラと武器の揺れを切り替えます。",
    "Set the display mode, rendering quality, and frame rate.": "画面モード、描画品質、フレームレートを設定します。",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Alien Trilogy: Remastered とオリジナル版のクレジットを見ます。",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "スクロールしてクレジットを見ます（Remastered、続いてオリジナル版）。",
    "Return to the main menu.": "メインメニューに戻ります。", "Return to the previous menu.": "前のメニューに戻ります。",
    "Difficulty stays locked for the current campaign.": "現在のキャンペーンでは難易度を変更できません。", "Difficulty is locked for this campaign.": "このキャンペーンの難易度は固定です。",
    "selected for the next mission": "を次のミッションに設定しました", "Select the easiest campaign difficulty.": "一番やさしい難易度を選びます。",
    "Select the standard campaign difficulty.": "標準の難易度を選びます。", "Select the hardest campaign difficulty.": "一番むずかしい難易度を選びます。",
    "Save anywhere: On": "どこでもセーブ：オン", "Save anywhere: Off": "どこでもセーブ：オフ", "Save anywhere": "どこでもセーブ",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "キャンペーン中いつでもポーズメニューからセーブ・ロードできます（F5でセーブ、F8でロード）。オフはオリジナル通りのセーブです。",
    "Save State": "ステートセーブ", "Load State": "ステートロード", "Save the game exactly as it is now.": "今の状態をそのままセーブします。",
    "Return to a moment you saved.": "セーブした時点に戻ります。", "Save the game exactly as it is now to this slot.": "今の状態をこのスロットにセーブします。",
    "Return to the moment saved in this slot.": "このスロットにセーブした時点に戻ります。", "Save anywhere is off (Options)": "どこでもセーブがオフです（オプション）",
    "Save states are for the solo campaign only": "ステートセーブは一人用キャンペーン専用です", "Cannot save now": "今はセーブできません",
    "Cannot save while dead": "死亡中はセーブできません", "Cannot save with a facehugger attached": "フェイスハガーに取り付かれている間はセーブできません",
    "This slot has no save state": "このスロットにはセーブがありません", "This save state is from another version of the game": "このセーブは別のバージョンのものです",
    "This save state is damaged": "このセーブは壊れています", "This file is not a save state": "セーブファイルではありません",
    "The saved mission is not installed": "セーブしたミッションがありません", "This save state is from a different map": "このセーブは別のマップのものです",
    # controls
    "Fire": "射撃", "Grenade / secondary fire": "グレネード / 副射撃", "Use": "使う", "Next weapon": "次の武器", "Previous weapon": "前の武器",
    "Sprint": "ダッシュ", "Objectives": "目標", "Auto mapper": "オートマッパー", "Auto Mapper": "オートマッパー", "Pause": "ポーズ", "Forward": "前進",
    "Backward": "後退", "Strafe left": "左へ移動", "Strafe right": "右へ移動", "Restart": "リスタート", "Left mouse": "マウス左", "Right mouse": "マウス右",
    "Middle mouse": "マウス中", "Mouse sensitivity": "マウス感度", "Invert mouse: On": "マウス上下反転：オン", "Invert mouse: Off": "マウス上下反転：オフ",
    "Invert mouse": "マウス上下反転", "Restore defaults": "初期設定に戻す", "Controller settings": "コントローラー設定",
    "Choose a new keyboard or mouse input for this action.": "この操作に割り当てるキーかマウスボタンを選びます。",
    "Press a key or mouse button. Esc cancels.": "キーかマウスボタンを押してください。Escで取消。",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "マウスでのカメラの回転速度を設定します。高DPIのマウスでは1.0未満にしてください。", "Reverse vertical mouse look.": "マウスの上下の向きを反転します。",
    "Reset the controls to their default settings.": "操作を初期設定に戻します。", "Adjust controller aim, vibration, and button bindings.": "コントローラーの照準、振動、ボタン配置を設定します。",
    # controller
    "Controller: On": "コントローラー：オン", "Controller: Off": "コントローラー：オフ", "Horizontal sensitivity": "横の感度", "Vertical sensitivity": "縦の感度",
    "Invert look: On": "視点上下反転：オン", "Invert look: Off": "視点上下反転：オフ", "Stick deadzone": "スティックの遊び", "Vibration": "振動",
    "Vibration: Off": "振動：オフ", "Remap buttons": "ボタン配置", "Test vibration": "振動テスト", "Restore controller defaults": "コントローラーを初期設定に",
    "Restore default layout": "初期配置に戻す", "No controller connected": "コントローラー未接続", "Controller": "コントローラー",
    "Enable or disable controller input.": "コントローラー入力を切り替えます。", "Adjust how fast the right stick turns the camera.": "右スティックでのカメラの回転速度です。",
    "Adjust how fast the right stick looks up and down.": "右スティックでの上下の視点速度です。", "Invert look": "視点上下反転",
    "Reverse vertical camera movement on the right stick.": "右スティックの上下の向きを反転します。", "Set how far a stick must move before it responds.": "スティックが反応するまでの遊びを設定します。",
    "Adjust controller rumble strength.": "振動の強さを設定します。", "Choose a controller input for each action.": "各操作のボタンを選びます。",
    "Play a short rumble on the connected controller.": "接続中のコントローラーを短く振動させます。", "Reset controller settings and bindings.": "コントローラーの設定と配置を戻します。",
    "Reset controller bindings to the default layout.": "ボタン配置を初期設定に戻します。", "Assign a different controller input to this action.": "この操作に別のボタンを割り当てます。",
    "Shows the currently detected controller.": "検出されたコントローラーです。", "Testing vibration": "振動テスト中", "Vibration is off": "振動はオフです",
    "Press a button/trigger.": "ボタンかトリガーを押してください。", "or Esc cancels.": "またはEscで取消。", "Default layout restored": "初期配置に戻しました",
    "Navigate": "選択", "Choose": "決定", "Assign": "割り当て", "Button assigned": "割り当てました", "Select": "選択", "Confirm": "決定",
    "Use / select": "使う / 選ぶ", "Resume": "再開", "Controller disconnected": "コントローラーが外れました",
    "Vibration is unavailable on this controller connection": "この接続では振動を使えません",
    "Hit vibration: Off": "被弾時の振動：オフ", "Hit vibration: Light": "被弾時の振動：弱", "Hit vibration: Strong": "被弾時の振動：強", "Hit vibration": "被弾時の振動",
    "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.": "ダメージを受けたときの振動です。「強」はダメージに応じて、「弱」は短い一定の振動です。",
    "Left stick": "左スティック", "Right stick": "右スティック", "D-pad up": "十字キー上", "D-pad down": "十字キー下", "D-pad left": "十字キー左", "D-pad right": "十字キー右",
    # volume
    "Sound Effects": "効果音", "Disc Music": "ディスク音楽", "Spatial audio: Headphones": "立体音響：ヘッドホン", "Spatial audio: Stereo": "立体音響：ステレオ",
    "Spatial audio": "立体音響", "Adjust the volume of effects, weapons, and menu sounds.": "効果音、武器、メニュー音の音量です。",
    "Adjust the volume of the original soundtrack.": "オリジナルサウンドトラックの音量です。", "Switch between headphone spatial audio and stereo.": "ヘッドホン用立体音響とステレオを切り替えます。",
    "Audio device could not start": "オーディオ機器を開始できませんでした",
    # graphics
    "Display: Windowed": "画面：ウィンドウ", "Display: Borderless fullscreen": "画面：ボーダーレス全画面", "Display: Fullscreen": "画面：全画面",
    "Resolution": "解像度", "Rendering: Full resolution": "描画：フル解像度", "Rendering: Performance": "描画：パフォーマンス", "Graphics API": "グラフィックAPI",
    "Software": "ソフトウェア", "Field of view": "視野角", "degrees": "度", "Aspect ratio": "画面比率", "Frame rate": "フレームレート",
    "Frame rate: Unlimited": "フレームレート：無制限", "Vertical sync: On": "垂直同期：オン", "Vertical sync: Off": "垂直同期：オフ",
    "Antialiasing: Off (GPU only)": "アンチエイリアス：オフ（GPUのみ）", "Antialiasing": "アンチエイリアス", "Antialiasing: Off": "アンチエイリアス：オフ",
    "Monitor": "モニター", "Primary display": "メインモニター", "Texture filtering: Nearest (software)": "テクスチャ補間：なし（ソフトウェア）",
    "Texture filtering: Bilinear": "テクスチャ補間：バイリニア", "Texture filtering: Nearest (original)": "テクスチャ補間：なし（オリジナル）",
    "Performance display: On (F10)": "パフォーマンス表示：オン（F10）", "Performance display: Off (F10)": "パフォーマンス表示：オフ（F10）",
    "Crosshair: Off": "照準：オフ", "Crosshair: Static": "照準：固定", "Crosshair: Reactive": "照準：可変", "Crosshair": "照準",
    "HD textures: On": "HDテクスチャ：オン", "HD textures: Off": "HDテクスチャ：オフ", "HD textures": "HDテクスチャ", "HD Texture Pack": "HDテクスチャパック",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "texturesフォルダに置いたElectronicRave氏のHDテクスチャパックを使います。GPUレンダラーが必要です。オフでオリジナルのままです。",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "HDテクスチャにはDirectX 11、DirectX 12、Vulkanのいずれかが必要です",
    "Free look: On": "フリールック：オン", "Free look: Off": "フリールック：オフ", "Free look": "フリールック", "Look (hold)": "見回す（長押し）",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "マウスか右スティックで上下を見ます。オフはオリジナルと同じ操作：「見回す」を押しながら前進/後退。",
    "CRT filter: Off": "CRTフィルター：オフ",
    "CRT filter: Game": "CRTフィルター：ゲーム",
    "CRT filter: Map": "CRTフィルター：マップ",
    "CRT filter: Both": "CRTフィルター：両方",
    "CRT filter": "CRTフィルター",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "ゲーム、オートマッパー、またはその両方に走査線とブラウン管の柔らかな縁を加え、昔のテレビのように見せます。",
    "Draw distance: Original": "描画距離：オリジナル",
    "Draw distance: Far": "描画距離：遠い",
    "Draw distance: Farther": "描画距離：さらに遠い",
    "Draw distance: Farthest": "描画距離：最大",
    "Draw distance": "描画距離",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "暗闇に溶け込むまでにレベルが照らされる距離です。オリジナルは元のゲームの短いフェードです。",
    "Always run: On": "常に走る：オン",
    "Always run: Off": "常に走る：オフ",
    "Always run": "常に走る",
    "Run without holding Sprint. Holding Sprint then walks instead.": "ダッシュを押さなくても走ります。ダッシュを押している間は歩きます。",
    "Enemy flinching: Original": "敵のひるみ：オリジナル",
    "Enemy flinching: Reduced": "敵のひるみ：少なめ",
    "Enemy flinching": "敵のひるみ",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "「少なめ」：敵がひるむのは毎回ではなく4発に1発になり、連射で動きを封じ続けられなくなります。ダメージは変わりません。",
    "Mouse 4": "マウス4",
    "Mouse 5": "マウス5",
    "Wheel up": "ホイール上",
    "Wheel down": "ホイール下",
    "Restart Mission": "ミッションをやり直す",
    "Start this mission again from its entrance, with the equipment you brought into it.": "このミッションを最初からやり直します。装備はミッション開始時のものに戻ります。",
    "Scroll the briefing with Up/Down or the mouse wheel.": "上下キーかマウスホイールでブリーフィングをスクロールします。",
    "Record replays: On": "リプレイを記録：オン",
    "Record replays: Off": "リプレイを記録：オフ",
    "Record replays": "リプレイを記録",
    "Delete Replay": "リプレイを削除",
    "Delete All Replays": "すべてのリプレイを削除",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "各ミッションとサバイバルを記録し、このページで見られるようにします。オフにするとディスク容量を節約できます。",
    "Delete this replay for good. Its screenshots are kept.": "このリプレイを完全に削除します。スクリーンショットは残ります。",
    "Keep this replay.": "このリプレイを残します。",
    "Delete every replay for good. Screenshots are kept.": "すべてのリプレイを完全に削除します。スクリーンショットは残ります。",
    "Keep your replays.": "リプレイを残します。",
    "Replay deleted": "リプレイを削除しました",
    "All replays deleted": "すべてのリプレイを削除しました",
    "The replay could not be deleted": "リプレイを削除できませんでした",
    "Weapon switch: Original": "武器切り替え：オリジナル",
    "Weapon switch: Fast": "武器切り替え：高速",
    "Weapon switch": "武器切り替え",
    "Level fades: On": "レベルのフェード：オン",
    "Level fades: Off": "レベルのフェード：オフ",
    "Level fades": "レベルのフェード",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "「オリジナル」は銃を画面外に下げてから次の武器を上げます（オリジナルと同じ）。「高速」はすぐに切り替えます。",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "レベル開始時にフェードインし、出口ではエレベーターで振り向きながらフェードアウトします。オフはすぐに読み込みます。",
    "Brightness": "明るさ", "# (original)": "#（オリジナル）",
    "Contrast": "コントラスト",
    "Gamma": "ガンマ",
    "Highlights": "ハイライト",
    "Midtones": "中間調",
    "Shadows": "シャドウ",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "暗い部分と明るい部分の差を強めたり弱めたりします。0がオリジナルです。",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "黒と白はそのままに、中間の明るさを上げ下げします。0がオリジナルです。",
    "Brighten or dim the lightest parts. 0 is the original.": "最も明るい部分を明るく、または抑えます。0がオリジナルです。",
    "Brighten or dim the middle shades. 0 is the original.": "中間の明るさを明るく、または抑えます。0がオリジナルです。",
    "Lift or deepen the darkest parts. 0 is the original.": "最も暗い部分を持ち上げる、または沈めます。0がオリジナルです。",
    "Keep these settings and return to Graphics.": "この設定を保存してグラフィックに戻ります。",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "明るさ、コントラスト、ガンマ、ハイライト、中間調、シャドウ。変更しながらゲーム画面をそのまま確認できます。",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "ステージを明るく、または暗くします。5がオリジナルです。HUDは変わりません。",
    "Reload": "リロード",
    "Damage flash: On": "被弾フラッシュ：オン", "Damage flash: Off": "被弾フラッシュ：オフ", "Damage flash": "被弾フラッシュ",
    "Flash the edges of the screen red when you are hurt. Off keeps the original look.": "ダメージを受けると画面の端が赤く光ります。オフはオリジナル通りです。",
    "Display": "画面", "Switch between windowed, borderless fullscreen, and fullscreen.": "ウィンドウ、ボーダーレス全画面、全画面を切り替えます。",
    "Choose the game's display resolution.": "画面の解像度を選びます。", "Rendering": "描画",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "フル解像度か、軽いパフォーマンス描画を選びます。",
    "Choose a renderer. Restart the game to apply the change.": "描画方式を選びます。変更は再起動後に反映されます。",
    "Adjust how much of the world is visible. HUD size stays the same.": "見える範囲を調整します。HUDの大きさは変わりません。",
    "Choose the shape of the gameplay area.": "ゲーム画面の比率を選びます。", "Set a maximum frame rate or allow unlimited FPS.": "最大フレームレートを設定するか、無制限にします。",
    "Vertical sync": "垂直同期", "Sync presentation to the monitor to reduce tearing.": "モニターに同期して画面のちらつきを減らします。",
    "Smooth geometry edges with MSAA on a GPU renderer.": "GPU描画でMSAAによる輪郭の補正をします。", "Choose which monitor displays the game.": "ゲームを表示するモニターを選びます。",
    "Texture filtering": "テクスチャ補間", "Choose sharp original pixels or smoother bilinear textures.": "オリジナルのくっきりしたドットか、滑らかなテクスチャを選びます。",
    "Performance display": "パフォーマンス表示", "Show or hide FPS and frame time. You can also press F10.": "FPSとフレーム時間を表示します。F10でも切り替えられます。",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "可変：武器ごとの照準が、射撃や移動で広がり、敵に重なると赤くなります。",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "バイリニア補間には DirectX 11、DirectX 12、Vulkan が必要です",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "MSAA には DirectX 11、DirectX 12、Vulkan が必要です",
    "Restart the game to apply the graphics API.": "グラフィックAPIの変更は再起動後に反映されます。",
    "Display mode unavailable. Using borderless fullscreen.": "その画面モードは使えません。ボーダーレス全画面にします。", "Auto": "自動",
    # slots and confirmations
    "No": "いいえ", "Yes": "はい", "Slot": "スロット", "- Empty": "- 空き", "- Level": "- レベル", "Empty": "空き", "This slot is empty.": "このスロットは空です。",
    "No valid progress save is available.": "使えるセーブがありません。", "Could not save to this slot.": "このスロットにセーブできませんでした。",
    "Load campaign progress and equipment from this slot.": "このスロットから進行状況と装備をロードします。",
    "Save the next mission and your carried equipment to this slot.": "次のミッションと装備をこのスロットにセーブします。",
    "Replace the current mission and choose a difficulty for a new campaign.": "現在のゲームを終え、難易度を選んで新しく始めます。",
    "Keep your current campaign.": "現在のキャンペーンを続けます。", "Restart this mission from its entrance.": "このミッションを最初からやり直します。",
    "Keep playing from your current position.": "今の場所からプレイを続けます。", "Close the game. Progress since your last save will be lost.": "ゲームを終了します。最後のセーブ以降の進行は失われます。",
    "Cancel and return to the previous screen.": "取り消して前の画面に戻ります。", "Close the map and return to the game.": "地図を閉じてゲームに戻ります。",
    # objectives
    "Eggs": "卵", "Facehuggers": "フェイスハガー", "Chestbursters": "チェストバスター", "Bambi aliens": "バンビ・エイリアン", "Warriors": "ウォーリアー",
    "Queen": "クイーン", "Ceiling aliens": "天井のエイリアン", "Colonists": "入植者", "Guards": "警備兵", "Soldiers": "兵士", "Synthetics": "シンセティック",
    "Handlers": "ハンドラー", "Explosive barrels": "爆発物の樽", "Crates": "木箱", "Reinforced barricades": "強化バリケード", "Control panels": "制御パネル",
    "Doors unlocked": "解錠したドア", "Lifts activated": "作動させたリフト", "ID tags": "IDタグ", "Objective type": "目標の種類",
    "Complete the mission objectives and reach the extraction point.": "ミッション目標を達成し、脱出地点に向かえ。",
    "Mission objectives incomplete — press B": "ミッション目標が未達成です - Bキーで確認", "Extraction complete": "脱出完了",
    # pickups and messages
    "Seismic charges": "震動爆薬", "Battery": "バッテリー", "Night vision goggles": "暗視ゴーグル", "9mm ammunition clip": "9mm弾マガジン",
    "Shotgun cartridges": "ショットガンの弾", "Pulse rifle clip": "パルスライフルのマガジン", "Grenades": "グレネード", "Flamethrower fuel": "火炎放射器の燃料",
    "Flamethower fuel": "火炎放射器の燃料", "Smartgun ammunition": "スマートガンの弾", "Identity tag": "IDタグ", "Hypo pack": "注射器パック", "Hypo Pack": "注射器パック",
    "Acid vest": "耐酸ベスト", "Body suit": "ボディスーツ", "Medikit": "メディキット", "MediKit": "メディキット", "DermPatch": "皮膚パッチ", "Boots": "ブーツ",
    "Protective boots": "防護ブーツ", "Adrenaline": "アドレナリン", "Adreneline burst": "アドレナリン", "Shoulder lamp": "ショルダーライト",
    "Shoulder Lamp": "ショルダーライト", "Night Vision": "暗視", "Item": "アイテム", "none": "なし",
    "Steam valve closed": "蒸気バルブを閉じた", "Flame jet shut down": "火炎噴射を止めた", "Invalid level action": "無効な操作です",
    "Power or another switch is required": "電源か別のスイッチが必要です", "Battery required": "バッテリーが必要です", "Panel already activated": "パネルは作動済みです",
    "Lift requires another switch": "リフトには別のスイッチが必要です", "This level mechanism is not integrated yet": "この仕掛けはまだ動きません",
    "No action linked to this panel": "このパネルは何にもつながっていません", "Panel activated": "パネル作動", "Panel inactive": "パネルは動きません",
    "Door activated": "ドアが開いた", "Door powered up": "ドアに電源が入った", "Door locked": "ドアはロックされている", "Lift activated": "リフト作動",
    "Activate the linked power or battery panel": "つながった電源かバッテリーのパネルを作動させてください",
    "Shoulder lamp recharged.": "ショルダーライトを充電しました。", "No shoulder lamp collected.": "ショルダーライトを持っていません。",
    "Auto Mapper not collected in this level": "このレベルではオートマッパーを持っていません", "No ammo available": "弾薬がない", "rounds available": "発",
    "No pulse rifle grenades": "パルスライフルのグレネードがない", "No seismic charges": "震動爆薬がない", "Lethal surface": "致命的な床",
    "Molten surface damage": "溶けた床でダメージ", "Corrosive surface damage": "腐食性の床でダメージ", "Restarted": "リスタート",
    "Resumed gameplay": "ゲームに戻りました", "Achievement unlocked": "実績獲得", "ALARM": "警報", "Enter: mission assessment": "Enter：ミッション評価",
    "Mission brief": "ミッション概要", "Incoming data transfer ...": "データ受信中 ...", "Reveal briefing": "概要を表示",
    "Hit Enter to Continue...": "Enterで続ける...", "Loading data": "データ読み込み中", "Game Over": "ゲームオーバー",
    "Health": "体力", "Armor": "アーマー", "RELOADING": "リロード中", "Live enemies": "残りの敵",
    # survival
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "クイーン2体撃破 - 補給物資投下", "THE QUEEN DESCENDS FROM HER THRONE.": "クイーンが玉座から降りてきた。",
    "THE QUEEN IS AGITATED.": "クイーンが苛立っている。", "THE QUEEN IS LIVID.": "クイーンが激怒している。", "THE QUEEN IS NOT PLEASED.": "クイーンはご機嫌ななめだ。",
    "Overrun": "全滅", "Could not save Survival run history.": "サバイバルの履歴を保存できませんでした。", "LAST LIFE": "残機なし",
    "QUEEN'S REVENGE!": "クイーンの逆襲！", "LEVEL CLEARED": "レベルクリア", "ALL FIVE QUEENS DEFEATED": "5体のクイーンを全滅させた",
    "EVERY WAVE SURVIVED": "全ウェーブ生存", "THE QUEEN IS DEAD": "クイーンを倒した", "(UNSCORED)": "（スコアなし）", "Score": "スコア",
    "Kills": "撃破数", "Time": "時間", "Accuracy": "命中率",
    # extermination
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "卵の間を制圧したら（全エイリアン、全タグ）、出口のエレベーターで部隊はクイーンの巣へ降りる。そこにはスマートガンがある。クイーンを倒せ。",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "クイーンの巣 - スマートガンで撃ちまくれ", "CREW ARCHIVES": "乗員記録室",
    "QUARANTINE LOCKERS": "隔離ロッカー", "RELAY CONTROL": "中継制御室", "COOLANT MONITORING": "冷却材監視室", "DEPARTURE LOUNGE": "出発ラウンジ",
    "SHUTTLE SECURITY": "シャトル警備室", "RECOVER ALL ID TAGS FIRST": "先にIDタグをすべて回収せよ", "CLEAR THE DECK FIRST": "先に区画を制圧せよ",
    "DEFEAT THE QUEEN BEFORE BOARDING": "乗り込む前にクイーンを倒せ", "CREW ID TAG RECOVERED": "乗員のIDタグを回収",
    "RECOVER THIS AREA'S ID TAGS FIRST": "先にこのエリアのIDタグを回収せよ", "CLEAR THIS AREA FIRST": "先にこのエリアを制圧せよ",
    "REVIVING HANDLER": "ハンドラーを救助中", "HANDLER": "ハンドラー", "IS BACK ON THEIR FEET": "が立ち上がった", "- ACCESS GRANTED": "- アクセス許可",
    "ACCESS GRANTED": "アクセス許可", "THE QUEEN IS DEAD - EXTRACTION INBOUND": "クイーンを倒した - 脱出機が向かっている",
    "EXTERMINATION COMPLETE - SHUTTLE AWAY": "殲滅完了 - シャトル発進", "KILL THE QUEEN": "クイーンを倒せ",
    "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "スマートガンを取り、クイーンを倒せ",
    "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "区画制圧 - クイーンの巣へのエレベーターへ",
    "DECK CLEAR - TO THE EXIT ELEVATOR": "区画制圧 - 出口のエレベーターへ", "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "エリアのタグ回収 - エレベーターへ",
    "(THIS AREA)": "（このエリア）", "FACE THE ELEVATOR WALL, USE: BACK TO": "エレベーターの壁を向いて「使う」：戻る先", "USE: OPEN": "使う：開ける",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "中にIDタグ：木箱を撃って開けろ", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "中にIDタグ：ロッカーを撃って開けろ",
    "USE: SEARCH BOX": "使う：箱を調べる", "USE: SEARCH LOCKER": "使う：ロッカーを調べる", "USE: TAKE TAG": "使う：タグを取る",
    "DOWN - HOLD USE TO REVIVE": "ダウン - 「使う」を長押しで救助", "DEFEAT THE QUEEN": "クイーンを倒せ",
    # photo mode and replays
    "Photo mode": "フォトモード", "PHOTO MODE - Press H to hide guides, Enter to capture": "フォトモード - Hでガイド非表示、Enterで撮影",
    "Photo saved": "写真を保存しました", "Could not save screenshot": "スクリーンショットを保存できませんでした",
    "- Paused (click to capture mouse)": "- 一時停止中（クリックでマウスを取り込み）",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "リプレイ一時停止   Space：再開   P：フォトモード   Esc：終了",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "リプレイ   Space：一時停止   P：フォトモード   Esc：終了",
    "Roll": "傾き", "Speed": "速度", "Filter": "フィルター", "Torch": "ライト", "Grid": "グリッド", "Off": "オフ", "Thirds": "三分割",
    "Depth of field": "被写界深度", "Depth of field: Off": "被写界深度：オフ", "Focus: centre of frame": "ピント：画面中央", "Capture": "撮影",
    "Camera Speed": "カメラ速度", "Grid: Off": "グリッド：オフ", "Grid: Rule of Thirds": "グリッド：三分割法", "Grid: Crosshair & Frame": "グリッド：十字と枠",
    "Studio Fill Light: ON": "補助ライト：オン", "Studio Fill Light: OFF": "補助ライト：オフ", "Camera Roll Reset": "カメラの傾きを戻しました",
    "Reset roll": "傾きを戻す", "Normal": "通常", "Noir (B&W)": "ノワール（白黒）", "Motion Tracker (Phosphor)": "モーショントラッカー（蛍光）",
    "Surveillance (CCTV)": "監視カメラ", "Hive Amber": "巣の琥珀色", "Sepia": "セピア", "Predator Tint": "プレデター風", "Noir": "ノワール",
    "Phosphor": "蛍光", "CCTV": "監視カメラ", "Sticks Fly / Look": "スティック：移動 / 視点", "Down / Up": "下 / 上",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD 移動   Space/C 上下   Z/X 傾き   R リセット   [ ] ズーム",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F フィルター   G グリッド   L ライト   . コマ送り   , / 被写界深度   Alt マウスでスライダー",
    "H Hide UI   Enter Capture   Esc Exit": "H 非表示   Enter 撮影   Esc 終了",
    # skulls
    "Acid Skull": "酸のスカル", "Crippled Skull": "鈍足のスカル", "Broken Visor Skull": "割れたバイザーのスカル", "Gun Malfunction Skull": "銃の故障のスカル",
    "Exoskeleton Upgrade Skull": "外骨格強化のスカル", "Trigger Finger Skull": "早撃ちのスカル", "Electric Boots Skull": "電撃ブーツのスカル",
    "Infinite Ammo Skull": "弾薬無限のスカル", "Honey, I Shrunk The Kids Skull": "「ミクロキッズ」のスカル", "Rocket Man Skull": "ロケットマンのスカル",
    "Last Stand Skull": "最後の抵抗のスカル", "No Resupply Skull": "補給なしのスカル", "Swarm Skull": "大群のスカル", "Chain Reaction Skull": "連鎖反応のスカル",
    "Facehugger Party Skull": "フェイスハガー祭りのスカル", "Lucky Dip Skull": "福袋のスカル", "Game Over, Man! Skull": "「ゲームオーバーだ！」のスカル",
    "Enemy acid deals twice the damage.": "敵の酸のダメージが2倍になります。", "Walk and sprint 25% slower.": "歩行とダッシュが25%遅くなります。",
    "Hides the gameplay HUD.": "ゲーム中のHUDが消えます。", "Firing uses twice the normal ammo.": "射撃で弾を2倍消費します。",
    "Xenos, the Queen, synths and humans have 25% more health.": "ゼノモーフ、クイーン、シンセティック、人間の体力が25%増えます。",
    "Fire twice as fast.": "2倍の速さで撃てます。", "Walk and sprint twice as fast.": "歩行とダッシュが2倍速くなります。",
    "Infinite ammo, charges and grenades.": "弾薬、爆薬、グレネードが無限になります。",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "一部の敵が半分や2倍の大きさに見えます。当たり判定は同じです。",
    "Every gun fires grenades using its own ammo.": "すべての銃が自分の弾でグレネードを撃ちます。", "You have one life for the entire run.": "残機は最初から最後まで1つです。",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "補給地点は最初だけ満タンで補充されません。敵のドロップはあります。",
    "25% more Xenos per wave. The active enemy limit stays the same.": "各ウェーブのゼノモーフが25%増えます。同時に出る敵の上限は同じです。",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "樽やグレネードで倒すと50%の確率でもう一度爆発します。",
    "Some Xenos are replaced by facehuggers each wave.": "各ウェーブで一部のゼノモーフがフェイスハガーになります。",
    "Each wave equips a random weapon you own and gives you ammo for it.": "ウェーブごとに持っている武器からランダムに装備し、その弾をもらえます。",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "敵のダメージが2倍。外骨格強化と一緒ならスコア20倍。",
    # achievements
    "Hicks would approve...": "ヒックスも認めるだろう...", "Relight my Fire...": "炎よ、再び...", "10x24mm caseless action.": "10x24mmケースレス弾。",
    "Time for Payback!": "お返しの時間だ！", "This thing is crap!": "こいつはガラクタだ！", "Eat that!": "くらえ！", "Let it burn!": "燃えろ！",
    "Colonial Marines' finest!": "植民地海兵隊の精鋭！", "There's nothing left of 'em!": "跡形もないぜ！", "Nothing can phase me!": "何も怖くない！",
    "Tough as old boots!": "古いブーツのようにタフ！", "I'll never get that time back...": "あの時間は戻らない...", "Red... or white gloop mist": "赤い...いや白いしぶき",
    "Green mush everywhere!": "緑のどろどろだらけ！", "Well done you.": "よくやった。", "Hold the line!": "持ちこたえろ！", "Hive cleaned out.": "巣を一掃した。",
    "Into the furnace.": "溶鉱炉へ。", "Forged in acid.": "酸で鍛えられた。", "Nobody home...": "留守のようだ...", "Scrap the lot of 'em!": "全部スクラップだ！",
    "Not a scratch.": "かすり傷ひとつない。", "Tour of duty.": "任務完遂。", "Skull and bones.": "スカルと骨。", "Last Marine standing.": "最後の海兵隊員。",
    "Better together.": "二人なら最強。", "Bug stomper.": "害虫駆除。",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "セクション1 レベル1「入口」でショットガンを手に入れる",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "セクション1 レベル2「外部施設」で火炎放射器を手に入れる",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "セクション1 レベル4「医療研究室」でパルスライフルを手に入れる",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "セクション2 レベル4「鉛精錬所」でスマートガンを手に入れる",
    "Kill 50 enemies with the Pistol (resets upon death)": "ピストルで敵を50体倒す（死ぬとリセット）",
    "Kill 100 enemies with the Shotgun (resets upon death)": "ショットガンで敵を100体倒す（死ぬとリセット）",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "火炎放射器で敵を75体倒す（死ぬとリセット）",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "パルスライフルで敵を200体倒す（死ぬとリセット）",
    "Kill 150 enemies with the Smartgun (resets upon death)": "スマートガンで敵を150体倒す（死ぬとリセット）",
    "Reach 400 health or more": "体力を400以上にする", "Reach 200 armour": "アーマーを200にする",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "ピストルでゼノモーフ・ウォーリアーを10体倒す（死ぬとリセット）",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "ショットガンで社の兵士、シンセティック、ハンドラーを15体倒す（死ぬとリセット）",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "スマートガンでフェイスハガーかチェストバスターを30体倒す（死ぬとリセット）",
    "Finish off an Alien Queen using the Pistol": "ピストルでエイリアン・クイーンにとどめを刺す",
    "Survive 5 waves in the Colony Hive": "コロニーの巣で5ウェーブ生き延びる", "Win the Colony Hive: all 10 waves and the Queen": "コロニーの巣で勝利する（全10ウェーブとクイーン）",
    "Survive 5 waves in the Foundry Lair": "鋳造所の巣で5ウェーブ生き延びる", "Win the Foundry Lair: all 10 waves and the Queen": "鋳造所の巣で勝利する（全10ウェーブとクイーン）",
    "Survive 5 waves in the Derelict Lair": "遺棄船の巣で5ウェーブ生き延びる", "Win the Derelict Lair: all 10 waves and the Queen": "遺棄船の巣で勝利する（全10ウェーブとクイーン）",
    "Win a Survival arena without losing a life": "残機を減らさずにサバイバルで勝利する", "Win all three Survival arenas": "3つのアリーナすべてで勝利する",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "スコア用スカルを3つ以上使ってサバイバルで勝利する",
    "Win a Survival arena with the Last Stand Skull on": "最後の抵抗のスカルを使ってサバイバルで勝利する",
    "Win a Survival arena in online co-op (not yet available)": "オンライン協力プレイでサバイバルに勝利する（未対応）",
    "Kill 250 enemies in one Survival run": "1回のサバイバルで敵を250体倒す",
    # the original program's text
    "Start game": "ゲーム開始", "Load game": "ロード", "Display credits": "クレジット", "Camera sway": "カメラの揺れ", "Enter password": "パスワード入力",
    "Controller options": "コントローラー設定", "Music volume": "音楽の音量", "Sound effects volume": "効果音の音量", "Video Mode": "ビデオモード",
    "Secrets:": "隠し部屋：", "Mission:": "ミッション：", "Aliens:": "エイリアン：", "Game Saved": "セーブしました", "SELECT CONTROL METHOD": "操作方法を選択",
    "EXIT GAME": "ゲーム終了", "CDDA VOLUME": "音楽の音量", "SFX VOLUME": "効果音の音量", "ARE YOU SURE ?": "よろしいですか？", "* Loading data *": "* 読み込み中 *",
    "Music": "音楽", "SFX": "効果音", "Quit": "終了", "Accept": "決定", "Delete": "削除", "NO": "いいえ", "YES": "はい", "None": "なし",
}
COUNTED = {
    "NEXT WAVE IN #": "次のウェーブまで #", "WAVE #/#": "ウェーブ #/#", "ENEMIES #": "敵 #", "LIVES #": "残機 #", "SCORE #": "スコア #",
    "# WAVES, # LIVES": "#ウェーブ、残機#", "# LIVES LEFT": "残機 #", "XENOS LEFT #": "残りのゼノモーフ #", "CREW ID TAGS # / #": "乗員IDタグ # / #",
    "Section # Level #": "セクション# レベル#", "Section # - Level #": "セクション# - レベル#", "Section # Supply Drop #": "セクション# 補給ポイント#",
    "# batteries available": "バッテリー #個", "Batteries #": "バッテリー #", "Kills #": "撃破数 #", "# Available": "#個", "Ammunition #": "弾薬 #",
    "Ammunition #   Clips #": "弾薬 #   マガジン #", "#/# unlocked": "#/# 獲得", "# points": "#ポイント", "Mission: #%": "ミッション：#%",
    "Required: #%": "必要：#%", "Track #": "トラック #", "Wave #": "ウェーブ #", "# degrees": "#度", "Slot #": "スロット #",
    "Slot # - Empty": "スロット # - 空き", "Slot # - Level #": "スロット # - レベル#",
    "Extermination level # saved to slot #": "殲滅作戦レベル#をスロット#に保存しました",
    "State saved to slot #": "スロット#にステートセーブしました", "State loaded from slot #": "スロット#からステートロードしました",
}
TITLES = {
    "OPTIONS": "オプション", "GRAPHICS": "グラフィック", "VOLUME": "音量", "CONTROLS": "操作設定", "CONTROLLER": "コントローラー",
    "CONTROLLER-BINDINGS": "ボタン配置", "DIFFICULTY": "難易度", "NEW-DIFFICULTY": "難易度", "SURVIVAL": "サバイバル", "COOP": "協力プレイ",
    "COOP-LOBBY": "ロビー", "COOP-PAUSE": "ポーズ", "COOP-SCORES": "スコア", "COOP-RESULTS": "結果", "STATS": "記録", "ACHIEVEMENTS": "実績",
    "UNLOCKED ACHIEVEMENTS": "獲得した実績", "REPLAYS": "リプレイ", "COLONY ISOLATION": "殲滅作戦", "EXTERMINATION LOAD": "殲滅作戦をロード",
    "EXTERMINATION SAVE": "殲滅作戦をセーブ", "LOAD": "ロード", "SAVE": "セーブ", "PASSWORD": "パスワード", "CONFIRM": "終了確認",
    "NEW-CONFIRM": "新しいゲーム", "RESTART-CONFIRM": "やり直しますか？", "CHEATS": "チート", "CREDITS": "クレジット", "MISSION": "ミッション",
    "MAP": "地図", "SURVIVAL RESULTS": "サバイバルの結果", "SURVIVAL-HISTORY": "サバイバル履歴", "STATE SAVE": "ステートセーブ", "STATE LOAD": "ステートロード",
    "PROGRESS NOT SAVED": "未セーブ",
}

# Briefings for the briefing screen (about 24 full-width characters to a line; &1 marks the highlighted words).
DUMP = """&0ここで装備を補充できるが、
&0この区域はまもなく自爆する。
&0ホバーできるのは&160秒&0だけだ。
#
&0撤収する前に、
&0しっかり武装しておけ。"""
TUNNELS = """&0換気ファンを短時間だけ止めた。
&0中に入り、囚人たちが隠した
&0物資で装備を補充しろ。
#
&0残り時間は&160秒&0と見ている。"""
INORGANICS = """&0建造物の中に無機物を
&0さらに検知した。
&0これも弾薬だと思われる。
#
&0&145秒&0以内に入って補給しろ。
&0危険な区域だ、時間が来たら
&0引き上げる。"""
BRIEFINGS = {
    "1.1.1": ("入口", """&0海兵隊の降下班のため、入口を
&0確保せよ。木箱と樽のバリケードを
&0取り除き、遭遇した&1ゼノモーフ&0は
&0すべて始末しろ。
#
&0なお、&1樽&0は輸送用の保護構造の
&0ため、9mmでは壊せない。
&0別の手段を探せ。"""),
    "1.1.2": ("外部施設", """&0中央の分岐室を探し、
&03つの制御パネルをすべて
&0作動させろ。これでコロニーの
&0奥へ進めるようになる。
#
&0&1震動爆薬&0は必ず拾っておけ。
&0&1仮設の壁&0を壊すのに必要だ。"""),
    "1.1.3": ("弾薬庫 1", DUMP), "1.1.4": ("弾薬庫 2", DUMP), "1.1.5": ("弾薬庫 3", DUMP),
    "1.2.2": ("娯楽室", """&0コロニーの奪還は順調だ。
&0しかし恐れていた通り、
&0&1警備員&0たちは感染している。
&0排除しなければならない。
#
&0&1照明をすべて&0点け、動くものは
&0すべて倒して撤収しろ。死体を
&0片付け、再入植に備える。"""),
    "1.3.1": ("医療研究室", """&0コロニーのこの区域も
&0完全に汚染されている。
#
&0&1敵の生命体&0をすべて排除しろ。
&0海兵隊が区域を確保し、疑わしい
&0生体サンプルを処分する。
#
&0&1IDタグ&0もすべて回収しろ。
&0無断でサンプルが持ち出されて
&0いないか確かめるためだ。"""),
    "1.4.1": ("ガレージ", """&0大規模感染の前、一部の入植者が
&0私利のためにサンプルを密輸
&0しようとしていた。表向きは
&0社の指示だったという。
#
&0ガレージはコロニーに出入りする
&0木箱の集積地だった。
&0&1木箱と中身をすべて破壊し&0、
&0この違法取引を断て。"""),
    "1.5.4": ("大気処理施設 下層", """&0この区画はゼノモーフにとって
&0理想的な繭の保管場所であり、
&0クイーンの巣の外縁と見られる。
#
&0以前、入植者を守るため
&0&1シンセティック&0を投入したが、
&0入植者は&1全員感染&0したようだ。
&0&1シンセティック&0はまだ警備を
&0続けている。排除して巣へ進め。"""),
    "1.5.5": ("警備用通路", """&0ここで装備を補充できる。
&0処理施設の熱がひどく、機体が
&0失速しかねない。ホバーできる
&0のは&130秒&0だけだ。"""),
    "1.6.1": ("大気処理施設 地下", """&0残っている入植者をすべて探し、
&0その&1IDタグ&0を回収しろ。
&0感染の速さと程度を調べる。
#
&0この&1入植者&0たちは生きていると
&0見ている。入植者が捕らえられて
&0いる巣がないか、区域を徹底的に
&0捜索してくれ。"""),
    "1.6.2": ("クイーンの巣", """&0どうやら&1クイーン&0を見つけたようだ。
&0奴を倒せ。生命の痕跡をすべて
&0消し去り、コロニーに再び
&0人を住まわせるために。
#
&0幸運を祈る。"""),
    "2.1.1": ("居住区", """&0刑務所はゼノモーフの&1新種&0に
&0奪われた。
#
&0生き物はすべて倒し、元囚人が
&0ため込んだ&1隠し武器&0を探し出せ。
&0何者にも邪魔はさせるな。"""),
    "2.1.2": ("食堂", """&0ここは最重警備区域だ。
#
&0囚人は全員姿を消した。
&0その&1IDタグ&0がこの区画に
&0散らばっている。
#
&0&1IDタグ&0をすべて&1回収&0しろ。
&0新種の能力を詳しく調べる。"""),
    "2.1.3": ("集会塔", """&0&1中央集会塔&0に入る必要がある。
&0古い設計のため、昇降台の制御
&0パネルの多くは、動かす仕掛け
&0から離れた場所にある。
#
&0&1リフトをすべて下ろし&0、
&0&1ドアをすべて開けて&0、塔全体を
&0自由に行き来できるようにしろ。"""),
    "2.2.2": ("鉛精錬所", """&0この区画は長く整備されず、
&0精錬所に通じる&1高圧ガス管&0の
&0多くが傷んでいて、とても危険だ。
#
&0&1火炎噴射口&0へのガスを制御する
&0パネルを見つけ、&1ガスを止めろ&0。"""),
    "2.4.2": ("トンネルとダクト", TUNNELS), "2.4.3": ("トンネルとダクト", TUNNELS),
    "2.3.1": ("採掘・精錬所", """&0またしても、私利のために
&0サンプルを地球へ送る違法な
&0計画があったとの情報が入った。
&0これは刑務所の教えに完全に&1反する&0。
#
&0サンプルが入っていそうな
&0&1木箱をすべて壊し&0、行く手を阻む
&0生物もすべて倒せ。"""),
    "2.3.2": ("溶鉱炉制御室", """&0高熱と高圧で蒸気管が破裂し、
&0この区域は非常に危険だ。
#
&0中に入り、&1蒸気&0の制御パネルを
&0見つけて&1止めろ&0。後続班が
&0安全に入れるようにするためだ。"""),
    "2.6.2": ("鉛の鋳型", """&0ゼノモーフの&1犬型種&0がいる区域に
&0降下してもらう。非常に危険で、
&0これまで区域の確保をすべて
&0阻んできた。
#
&0中に入り、中央の部屋の
&0&1制御パネルでドアをすべて開け&0、
&0&1全エリアに入れるようにしろ&0。"""),
    "2.6.3": ("クイーンの巣", """&0クイーンの居場所がわかった。
&0刑務所を他の囚人のために
&0建て直すには、奴を倒すしかない。
#
&0&1奴&0と&1その子&0を倒せ。
&0この化け物の痕跡をすべて
&0片付けるために。"""),
    "3.1.1": ("トンネル", """&0最初の感染は、この遺棄された
&0&1骨の船&0から始まったと見ている。
&0この星のゼノモーフの起源を
&0突き止めるため、調査が必要だ。
#
&0生体機械の&1リフト&0を使い、
&0操縦士の間までの道を開け。
&0我々が入って死骸を回収し、
&0調べた上で処分する。"""),
    "3.2.1": ("操縦士の間", """&0この部屋から骨の船の全域に
&0行けるようになった。
&0&1使えるエアロック&0を探して奥へ進め。
#
&0この中心部から船の各区画を
&0確保し、上陸班が自由に入れる
&0ようにしろ。"""),
    "3.3.1": ("峡谷と地下墓地", """&0以前この区域を確保しようと
&0した際、ゼノモーフの&1犬型種&0が
&0逃げ出した。
#
&0奴らが潜む隠れ家を探し、
&0&1そのゼノモーフどもを倒せ&0。"""),
    "3.2.2": ("操縦士の間", """&0よくやった。船の中央部に戻り、
&0&1もう一つのエアロック&0を開けた。
#
&0ぐずぐずするな。確保すべき
&0区域はまだある。時間がない。"""),
    "3.5.1": ("隠し部屋", """&0前回の上陸班は捕まり、
&0感染してしまった。彼らを見つけて
&0始末しろ。これ以上仲間を
&0増やさせないためだ。
#
&0一人ずつ&1始末した&0証拠として、
&0&1IDタグ&0を回収するのを忘れるな。"""),
    "3.5.2": ("無機物区画 1", """&0成体のゼノモーフがいる区域の
&0近くで無機物を検知した。
&0弾薬だと思われる。
#
&0&145秒&0以内に入って補給しろ。
&0危険な区域だ、時間が来たら
&0引き上げる。"""),
    "3.2.3": ("操縦士の間", """&0船の&1中央の部屋&0に戻ってきた。
&0君の働きで、確保できる区画が
&0また一つ開いた。
#
&0ただ、うっかり&1ゼノモーフ&0を
&0この部屋に入れてしまったようだ。
&0先へ進む前に&1片付けて&0おけ。"""),
    "3.7.1": ("降下リフト", """&0サンプルの&1密輸者&0を&1防ぐ&0ため、
&0以前ここに&1シンセティック&0を
&0配置した。もう撤去できない。
&0奴らは見つけ次第殺しに来る。
#
&0検討の結果、社はこの...従業員の
&0損失に耐えられると判断した。
&0区域に入れるよう、&1排除しろ&0。"""),
    "3.5.3": ("無機物区画 2", INORGANICS),
    "3.2.4": ("操縦士の間", """&0船の中央の部屋に戻ってきた。
&0君の働きで、確保できる区画が
&0また一つ開いた。ウォーリアーの
&0数から見て、骨の船のかなり
&0奥まで来ているはずだ。"""),
    "3.8.1": ("卵の間", """&0君は&1中央&0の孵化場の&1近く&0にいる。
&0そこには大きなコロニーでも
&0感染させられるほどの卵がある。
#
&0&1卵&0をすべて&1破壊&0しろ。
&0この荒れ果てた地を訪れる
&0者たちの未来のために。"""),
    "3.2.5": ("操縦士の間", """&0骨の船の最後の区画に
&0近づいている。気をつけろ、
&0&1クイーン&0が巣を作っているとの
&0情報がある。
#
&0&1中央の部屋&0の脅威をすべて
&0取り除け。死んだ操縦士を
&0回収して調べたい。"""),
    "3.9.1": ("クイーンの巣", """&0最後の任務だ。
#
&0すべては始まった場所で終わる。
#
&0必ず&1成功&0させろ。
#"""),
}


def main():
    entries = dict(UI)
    for english, japanese in {**LEVELS, **ARENAS, **DIFFICULTIES}.items():
        entries.setdefault(english, japanese)
    levels = [("1", "1", "Entrance"), ("1", "2", "Outer Complex"), ("1", "3", "Recreation Rooms"), ("1", "4", "Medical Lab"),
              ("1", "5", "Garage"), ("1", "6", "Atmosphere Processor"), ("1", "7", "Atmosphere Basement"), ("1", "8", "Queen's Lair 1"),
              ("2", "1", "Living Quarters"), ("2", "2", "Canteen"), ("2", "3", "Meeting Tower"), ("2", "4", "Leadworks"),
              ("2", "5", "Mining and Smelting"), ("2", "6", "Furnace Controls"), ("2", "7", "Lead Mould"), ("2", "8", "Queen's Lair 2"),
              ("3", "1", "Tunnels"), ("3", "2", "Canyons and Catacombs"), ("3", "3", "Secrets"), ("3", "4", "Drop Lifts"),
              ("3", "5", "Egg Chambers"), ("3", "6", "Queen's Lair 3")]
    for section, level, name in levels:
        ja = LEVELS[name]
        entries[f"Complete Section {section} Level {level}: {name}"] = f"セクション{section} レベル{level}「{ja}」をクリアする"
        entries[f"Complete Section {section} Level {level} ({name}) with 100% kills, secrets and objectives"] = \
            f"セクション{section} レベル{level}「{ja}」を撃破・隠し部屋・目標すべて100%でクリアする"
        for difficulty, ja_difficulty in DIFFICULTIES.items():
            entries[f"Complete Section {section} Level {level} ({name}) on {difficulty} difficulty"] = \
                f"セクション{section} レベル{level}「{ja}」を難易度「{ja_difficulty}」でクリアする"
    drops = [("1", "1", "Ammunition Dump"), ("1", "2", "Ammunition Dump 2"), ("1", "3", "Ammunition Dump 3"), ("1", "4", "Security Catwalks"),
             ("2", "1", "Tunnels and Ducts 1"), ("2", "2", "Tunnels and Ducts 2"), ("3", "1", "Inorganics 1"), ("3", "2", "Inorganics 2")]
    for section, drop, name in drops:
        entries[f"Find and complete Section {section} Supply Drop {drop}: {name}"] = \
            f"セクション{section}の補給ポイント{drop}「{LEVELS[name]}」を見つけてクリアする"
    entries.update(TITLES)
    entries.update(COUNTED)
    lines = ["// Alien Trilogy: Remastered - Japanese language pack (written for this game; tools/build_japanese_pack.py).",
             "// Corrections welcome: edit this file, or the tables in tools/build_japanese_pack.py.",
             "@name 日本語", "@code ja", ""]
    for english, japanese in entries.items():
        lines += [english.replace("\n", "\\n"), "= " + japanese.replace("\n", "\\n"), ""]
    for code, (title, body) in BRIEFINGS.items():
        lines += [f"@mission {code}", f"@title {title}"] + body.split("\n") + ["@end", ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"{OUT}: {len(entries)} lines, {len(BRIEFINGS)} briefings")


if __name__ == "__main__":
    main()

"""Write languages/ru.txt, the Russian language pack, from the translations below.

The pack is an ordinary language pack (decompilation/cpp/ExplorerLanguage.h); this script only keeps its many
repeated lines (levels, achievements, counters) consistent. Edit the tables here, or the pack itself.

Usage: python tools/build_russian_pack.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "languages" / "ru.txt"

# ---- Names used in many lines -------------------------------------------------------------------------------------
LEVELS = {
    "Entrance": "Вход", "Outer Complex": "Внешний комплекс", "Recreation Rooms": "Комнаты отдыха",
    "Medical Lab": "Медлаборатория", "Medical Laboratory": "Медицинская лаборатория", "Garage": "Гараж",
    "Atmosphere Processor": "Атмосферный процессор", "Atmosphere Basement": "Подвал атмосферного процессора",
    "Atmosphere Sub-level": "Нижний ярус атмосферного процессора",
    "Atmosphere Sub-Basement": "Подвал атмосферного процессора",
    "Queen's Lair": "Логово Королевы", "Queen's lair": "Логово Королевы", "Queens lair": "Логово Королевы",
    "Queen's Lair 1": "Логово Королевы 1", "Queen's Lair 2": "Логово Королевы 2", "Queen's Lair 3": "Логово Королевы 3",
    "Ammunition Dump": "Склад боеприпасов", "Ammunition Dump 1": "Склад боеприпасов 1",
    "Ammunition Dump 2": "Склад боеприпасов 2", "Ammunition Dump 3": "Склад боеприпасов 3",
    "Security Catwalks": "Мостки охраны", "Living Quarters": "Жилой блок", "Living Area": "Жилой блок",
    "Canteen": "Столовая", "Meeting Tower": "Башня собраний", "Leadworks": "Свинцовый цех",
    "Mining and Smelting": "Добыча и плавка", "Furnace Controls": "Управление печами", "Lead Mould": "Литейная форма",
    "Tunnels and Ducts": "Туннели и воздуховоды", "Tunnels and Ducts 1": "Туннели и воздуховоды 1",
    "Tunnels and Ducts 2": "Туннели и воздуховоды 2", "Tunnels": "Туннели", "Tunnels.": "Туннели",
    "Canyons and Catacombs": "Каньоны и катакомбы", "Secrets": "Тайники", "Drop Lifts": "Спускные лифты",
    "Droplifts": "Спускные лифты", "Egg Chambers": "Кладки яиц", "Inorganics 1": "Неорганика 1",
    "Inorganics 2": "Неорганика 2", "Pilot's Chamber": "Зал пилота",
    # the program's own level list (lower case as it has them)
    "Pilots chambers 1": "Зал пилота 1", "Pilots chambers 2": "Зал пилота 2", "Pilots chambers 3": "Зал пилота 3",
    "Pilots chambers 4": "Зал пилота 4", "Pilots chambers 5": "Зал пилота 5", "Inorganics": "Неорганика",
    "Drop lifts": "Спускные лифты", "Egg chambers": "Кладки яиц", "Canyons and catacombs": "Каньоны и катакомбы",
    "Lead mould": "Литейная форма", "Furnace controls": "Управление печами", "Tunnels and ducts 1": "Туннели и воздуховоды 1",
    "Tunnels and ducts 2": "Туннели и воздуховоды 2", "Meeting tower": "Башня собраний", "Living quarters": "Жилой блок",
    "Atmosphere basement": "Подвал атмосферного процессора", "Security catwalks": "Мостки охраны",
    "Atmosphere processor": "Атмосферный процессор", "Ammunition dump 3": "Склад боеприпасов 3",
    "Ammunition dump 2": "Склад боеприпасов 2", "Ammunition dump": "Склад боеприпасов", "Med. lab": "Медлаборатория",
    "Recreation rooms": "Комнаты отдыха", "Outer complex": "Внешний комплекс",
}
ARENAS = {"Colony Hive": "Улей колонии", "Foundry Lair": "Логово литейной", "Derelict Lair": "Логово корабля"}
DIFFICULTIES = {"Acid Reign": "Кислотное царство", "Raging Terror": "Неистовый ужас", "Xenomania": "Ксеномания"}

# ---- Interface ----------------------------------------------------------------------------------------------------
UI = {
    # main menu and its descriptions
    "Continue": "Продолжить", "Continue from mission": "Продолжить с задания", "with your saved equipment.": "с сохранённым снаряжением.",
    "Return to your current game.": "Вернуться в текущую игру.", "Resume Game": "Продолжить игру", "Start": "Начать",
    "Choose a difficulty and begin the solo campaign.": "Выберите сложность и начните одиночную кампанию.",
    "Extermination": "Истребление",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "Охотьтесь на ксеноморфов с отрядом укротителей в трёх заданиях на колонии.",
    "Survival": "Выживание",
    "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "Отбивайте волны в классическом выживании или сразитесь с пятью Королевами в «Мести Королевы!».",
    "Custom Maps": "Свои карты", "Custom map support is planned for a future update.": "Поддержка своих карт появится в будущем обновлении.",
    "Online Co-Op": "Сетевая кооперативная игра", "Online Co-op": "Сетевая кооперативная игра",
    "Host or join the full campaign or either Survival mode with a friend.": "Создайте игру или присоединитесь к другу: вся кампания или любой режим выживания.",
    "Load": "Загрузить", "Choose an end-of-mission save and restore your equipment and progress.": "Выберите сохранение после задания и верните снаряжение и прогресс.",
    "Options": "Настройки", "Adjust graphics, display, audio, and controls.": "Графика, экран, звук и управление.",
    "Enter Password": "Ввести пароль", "Enter an original level password or cheat code.": "Введите пароль уровня из оригинала или чит-код.",
    "Stats": "Статистика", "Review campaign progress, Survival records, and achievements.": "Прогресс кампании, рекорды выживания и достижения.",
    "Replays": "Повторы", "Watch recorded gameplay and open its screenshots.": "Смотрите записанную игру и её снимки экрана.",
    "Exit": "Выход", "Close Alien Trilogy and return to Windows.": "Закрыть Alien Trilogy и вернуться в Windows.",
    "F1: Options": "F1: Настройки", "Arrow keys: select/change   Enter: confirm   Esc: back": "Стрелки: выбор/изменение   Enter: подтвердить   Esc: назад",
    # stats
    "Victory": "Победа", "Campaign missions cleared": "Пройдено заданий кампании", "Perfect": "Идеально",
    "Survival runs": "Забегов на выживание", "Wins": "Побед", "Survival kills": "Убийств в выживании", "Deaths": "Смертей",
    "Ammo used": "Потрачено патронов", "Minutes played": "Минут в игре", "Best score": "Лучший счёт", "Best waves": "Больше всего волн",
    "Achievements": "Достижения", "Points": "Очки", "Saved replays": "Сохранённые повторы",
    # extermination menu
    "Continue Extermination - Level": "Продолжить истребление - уровень", "3: Queen's Lair": "3: Логово Королевы",
    "Play Extermination": "Играть в истребление", "Load Extermination": "Загрузить истребление", "Back": "Назад",
    "Continue Extermination": "Продолжить истребление",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "Очистите три палубы колонии, соберите жетоны экипажа и убейте Королеву.",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "Продолжите с достигнутого уровня истребления (у него своё сохранение, отдельно от сюжета и кооператива).",
    "Play the Extermination level saved in this slot.": "Играть уровень истребления из этой ячейки.",
    "Save this Extermination level to this slot (you restart it from its beginning).": "Сохранить этот уровень истребления в эту ячейку (он начнётся заново).",
    "Save this Extermination level to one of Extermination's own slots.": "Сохранить этот уровень в одну из ячеек истребления.",
    "Load a level from Extermination's own save slots.": "Загрузить уровень из ячеек истребления.",
    "Play an Extermination level from one of its three save slots.": "Играть уровень истребления из одной из трёх ячеек.",
    "Extermination level": "Уровень истребления", "saved to slot": "сохранён в ячейку",
    # replays, stats pages
    "Watch Replay": "Смотреть повтор", "Screenshots": "Снимки экрана", "Older Replay": "Предыдущий повтор", "Newer Replay": "Следующий повтор",
    "Unlocked Achievements": "Полученные достижения", "All Achievements": "Все достижения", "Survival Run History": "История выживания",
    "Previous achievement": "Предыдущее достижение", "Next achievement": "Следующее достижение",
    "No recorded gameplay yet.": "Записанной игры пока нет.", "No achievements unlocked yet.": "Достижений пока нет.",
    "points": "очков", "Unlocked": "Получено", "Locked": "Не получено", "/101 unlocked": "/101 получено",
    "No Survival runs recorded.": "Забегов на выживание пока нет.", "Run History": "История забегов",
    "Previous run": "Предыдущий забег", "Next run": "Следующий забег", "Main menu": "Главное меню",
    "Play the selected recorded mission or Survival run.": "Смотреть выбранное записанное задание или забег.",
    "Open the screenshot folder for this replay.": "Открыть папку снимков этого повтора.",
    "Select an older recording.": "Выбрать более раннюю запись.", "Select a more recent recording.": "Выбрать более позднюю запись.",
    "Browse the achievements you have earned.": "Просмотреть полученные достижения.",
    "Browse the full achievement list and its requirements.": "Весь список достижений и условия.",
    "Review kills, accuracy, waves, and score for each recorded run.": "Убийства, меткость, волны и счёт каждого забега.",
    "View the previous achievement in this list.": "Предыдущее достижение в списке.", "View the next achievement in this list.": "Следующее достижение в списке.",
    "View an older Survival run.": "Более ранний забег.", "View a more recent Survival run.": "Более поздний забег.",
    "No screenshots for this replay yet.": "У этого повтора пока нет снимков.", "Could not open the screenshots folder.": "Не удалось открыть папку снимков.",
    "Replay data could not be played.": "Не удалось воспроизвести повтор.", "Replay recording stopped": "Запись повтора остановлена",
    # survival menu
    "Arena": "Арена", "Xeno Skulls": "Ксеночерепа", "Play Classic Survival": "Классическое выживание", "Play Queen's Revenge!": "Месть Королевы!",
    "Scoring Skulls": "Черепа на очки", "Fun Skulls": "Черепа для забавы", "ON": "ВКЛ", "OFF": "ВЫКЛ", "No score": "Без очков",
    "Survive ten waves and defeat the final Queen in the selected arena.": "Переживите десять волн и убейте последнюю Королеву на выбранной арене.",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "Выбор арены: Улей колонии, Логово литейной или Логово корабля.",
    "Start with all five weapons and defeat five Queens in one wave.": "Начните со всем оружием и убейте пять Королев за одну волну.",
    "Choose modifiers for your next Survival run.": "Модификаторы для следующего забега.",
    "Increase the challenge for a higher final score.": "Усложните игру ради большего счёта.",
    "Change the rules for fun and disable scoring for the run.": "Измените правила ради забавы; счёт не ведётся.",
    "Enabling any Fun Skull makes the run unscored.": "С любым черепом для забавы счёт не ведётся.",
    "Arena map unavailable": "Карта арены недоступна", "White: start\nAmber: elevators": "Белый: старт\nЯнтарный: лифты",
    "Missing arena files for": "Нет файлов арены", "Classic Survival": "Классическое выживание", "Queen's Revenge!": "Месть Королевы!",
    "Campaign": "Кампания",
    # co-op
    "Host game": "Создать игру", "Host IP": "IP хоста", "Paste invitation code": "Вставить код приглашения",
    "Invitation code: pasted": "Код приглашения: вставлен", "Join game": "Присоединиться", "Difficulty": "Сложность", "TCP port": "TCP-порт",
    "Mode": "Режим", "Mode: Campaign": "Режим: кампания", "Mode: Classic Survival": "Режим: классическое выживание",
    "Mode: Queen's Revenge!": "Режим: Месть Королевы!", "Start session": "Начать сеанс", "Copy invitation code": "Копировать код приглашения",
    "Leave lobby": "Покинуть лобби", "Ready - waiting": "Готов - ждём", "Ready": "Готов", "Scores": "Счёт", "Exit to main menu": "Выйти в главное меню",
    "Return to co-op lobby": "Вернуться в лобби", "Disconnect": "Отключиться", "TEAM SCORE": "СЧЁТ КОМАНДЫ",
    "Open a lobby using the selected mode and arena.": "Создать лобби с выбранным режимом и ареной.",
    "Choose the campaign or a Survival mode.": "Кампания или один из режимов выживания.",
    "Enter the host's IP address before joining.": "Введите IP-адрес хоста перед подключением.",
    "Connect using the host's address, TCP port, and invitation code.": "Подключиться по адресу хоста, TCP-порту и коду приглашения.",
    "Set the connection port. Both players must use the same port.": "Порт соединения. У обоих игроков он должен совпадать.",
    "Start the selected mode once your teammate is ready.": "Начать выбранный режим, когда напарник готов.",
    "Copy the session invitation to share with your teammate.": "Скопировать приглашение для напарника.",
    "Close your connection and return to the main menu.": "Разорвать соединение и вернуться в главное меню.",
    "You are ready. The host can start the campaign.": "Вы готовы. Хост может начинать.",
    "Tell the host you are ready to play.": "Сообщить хосту, что вы готовы.", "View the team's points, kills, and deaths.": "Очки, убийства и смерти команды.",
    "Return to the lobby with your teammate after the campaign.": "Вернуться в лобби с напарником после кампании.",
    "Leave the co-op session and return to the main menu.": "Покинуть сеанс и вернуться в главное меню.",
    "The host advances after a pass or retries a failed mission.": "Хост продолжает после успеха или повторяет проваленное задание.",
    "Paste the invitation code shared by the host.": "Вставьте код приглашения от хоста.",
    "Set the difficulty for the next hosted campaign.": "Сложность следующей кампании, которую вы создадите.",
    "Type the host IPv4 address. Enter to finish.": "Введите IPv4-адрес хоста. Enter - готово.",
    "Type TCP port (1-65535). Enter to finish.": "Введите TCP-порт (1-65535). Enter - готово.",
    "Unavailable during co-op": "Недоступно в кооперативе", "Cheats unavailable in co-op": "Читы недоступны в кооперативе",
    "Cheats are disabled during online co-op.": "Читы отключены в сетевой игре.",
    # pause menu
    "9mm Pistol": "9-мм пистолет", "Shotgun": "Дробовик", "Flamethrower": "Огнемёт", "Pulse Rifle": "Импульсная винтовка",
    "Smart Gun": "Смартган", "Smartgun": "Смартган", "Pulse rifle": "Импульсная винтовка", "Pistol": "Пистолет", "9mm automatic": "9-мм автомат",
    "Batteries": "Батареи", "Mission": "Задание", "Save Game": "Сохранить игру", "Load Game": "Загрузить игру", "Exit Game": "Выйти из игры",
    "Selected": "Выбрано", "Available": "Доступно", "Not available": "Недоступно", "Ammunition": "Боеприпасы", "Clips": "Обоймы",
    "Inspect this weapon and equip it if you own it.": "Осмотреть оружие и взять его, если оно у вас есть.",
    "Check available batteries and use one on a nearby compatible panel.": "Проверить батареи и вставить одну в ближайшую подходящую панель.",
    "Review mission objectives and the map if you have the Auto Mapper.": "Цели задания и карта, если у вас есть автокарта.",
    "End the current session and return to the title screen.": "Завершить сеанс и вернуться на титульный экран.",
    "Return to the title screen.": "Вернуться на титульный экран.", "Open the confirmation to quit Alien Trilogy.": "Выйти из Alien Trilogy.",
    "batteries available": "батарей доступно", "Weapon not available": "Оружие недоступно",
    "You have not collected this weapon.": "У вас нет этого оружия.",
    # results and assessment
    "Retry Mission": "Повторить задание", "Quit Game": "Выйти из игры", "Continue game": "Продолжить игру", "Save game": "Сохранить игру",
    "MISSION ASSESSMENT": "ИТОГИ ЗАДАНИЯ", "Aliens": "Чужие", "Secrets": "Тайники", "ENTER PASSWORD": "ВВЕДИТЕ ПАРОЛЬ",
    "LEVEL PASSWORD": "ПАРОЛЬ УРОВНЯ", "MISSION COMPLETE": "ЗАДАНИЕ ВЫПОЛНЕНО", "MISSION FAILED": "ЗАДАНИЕ ПРОВАЛЕНО", "Required": "Нужно",
    "Continue to the mission result options.": "Перейти к итогам задания.", "Reveal the full mission statistics.": "Показать всю статистику задания.",
    "Restart the failed mission from its entrance.": "Начать проваленное задание с начала.", "Proceed to the next mission.": "Перейти к следующему заданию.",
    "Choose a slot for your mission progress and equipment.": "Выберите ячейку для прогресса и снаряжения.",
    "Progress and carried loot saved.": "Прогресс и снаряжение сохранены.", "Enter": "Ввод",
    "Submit the entered level password or cheat code.": "Подтвердить введённый пароль или чит-код.",
    "CHEATS ACTIVATED": "ЧИТЫ ВКЛЮЧЕНЫ", "INVALID PASSWORD": "НЕВЕРНЫЙ ПАРОЛЬ",
    # cheats
    "Player indestructible: On": "Неуязвимость: вкл", "Player indestructible: Off": "Неуязвимость: выкл",
    "Unlimited ammunition: On": "Бесконечные патроны: вкл", "Unlimited ammunition: Off": "Бесконечные патроны: выкл",
    "Gimme weapons": "Дай оружие", "Starting level": "Начальный уровень", "Player indestructible": "Неуязвимость",
    "Toggle protection from damage.": "Включить или выключить защиту от урона.", "Unlimited ammunition": "Бесконечные патроны",
    "Toggle unlimited ammunition.": "Включить или выключить бесконечные патроны.", "Grant all weapons.": "Выдать всё оружие.",
    "Choose which mission a new campaign starts on.": "С какого задания начнётся новая кампания.",
    "Manage the cheats unlocked by password.": "Читы, открытые паролем.",
    # options
    "SFX and music": "Звуки и музыка", "Controls": "Управление", "Camera Sway": "Покачивание камеры", "Graphics": "Графика",
    "Credits": "Авторы", "Language": "Язык", "Cheats": "Читы", "Volume": "Громкость", "Difficulty (Locked)": "Сложность (заблокирована)",
    "Camera Sway: On": "Покачивание камеры: вкл", "Camera Sway: Off": "Покачивание камеры: выкл",
    "Choose the language the game is shown in. Language packs go in the languages folder.": "Язык игры. Языковые пакеты лежат в папке languages.",
    "Adjust sound effects, music, and headphone audio.": "Звуковые эффекты, музыка и звук для наушников.",
    "Set keyboard, mouse, and controller inputs.": "Клавиатура, мышь и геймпад.", "Choose the default difficulty for a new campaign.": "Сложность новой кампании.",
    "Toggle camera and weapon movement while walking or running.": "Покачивание камеры и оружия при ходьбе и беге.",
    "Set the display mode, rendering quality, and frame rate.": "Режим экрана, качество изображения и частота кадров.",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Авторы Alien Trilogy: Remastered и оригинальной игры.",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "Листайте: авторы Alien Trilogy: Remastered, затем оригинала.",
    "Return to the main menu.": "Вернуться в главное меню.", "Return to the previous menu.": "Вернуться в предыдущее меню.",
    "Difficulty stays locked for the current campaign.": "В текущей кампании сложность не меняется.",
    "Difficulty is locked for this campaign.": "В этой кампании сложность заблокирована.",
    "selected for the next mission": "- выбрано для следующего задания",
    "Select the easiest campaign difficulty.": "Самая лёгкая сложность.", "Select the standard campaign difficulty.": "Обычная сложность.",
    "Select the hardest campaign difficulty.": "Самая высокая сложность.",
    # controls
    "Fire": "Огонь", "Grenade / secondary fire": "Граната / второй режим", "Use": "Использовать", "Next weapon": "Следующее оружие",
    "Previous weapon": "Предыдущее оружие", "Sprint": "Бег", "Objectives": "Цели", "Auto mapper": "Автокарта", "Auto Mapper": "Автокарта",
    "Pause": "Пауза", "Forward": "Вперёд", "Backward": "Назад", "Strafe left": "Шаг влево", "Strafe right": "Шаг вправо", "Restart": "Заново",
    "Left mouse": "Левая кнопка мыши", "Right mouse": "Правая кнопка мыши", "Middle mouse": "Средняя кнопка мыши",
    "Mouse sensitivity": "Чувствительность мыши", "Invert mouse: On": "Инверсия мыши: вкл", "Invert mouse: Off": "Инверсия мыши: выкл",
    "Invert mouse": "Инверсия мыши", "Restore defaults": "По умолчанию", "Controller settings": "Настройки геймпада",
    "Choose a new keyboard or mouse input for this action.": "Назначьте клавишу или кнопку мыши этому действию.",
    "Press a key or mouse button. Esc cancels.": "Нажмите клавишу или кнопку мыши. Esc - отмена.",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "Скорость поворота камеры мышью. Для мышей с высоким DPI выбирайте значения ниже 1.0.", "Reverse vertical mouse look.": "Обратить вертикальный обзор мышью.",
    "Reset the controls to their default settings.": "Вернуть управление по умолчанию.",
    "Adjust controller aim, vibration, and button bindings.": "Прицеливание, вибрация и кнопки геймпада.",
    # controller
    "Controller: On": "Геймпад: вкл", "Controller: Off": "Геймпад: выкл", "Horizontal sensitivity": "Чувствительность по горизонтали",
    "Vertical sensitivity": "Чувствительность по вертикали", "Invert look: On": "Инверсия обзора: вкл", "Invert look: Off": "Инверсия обзора: выкл",
    "Stick deadzone": "Мёртвая зона стика", "Vibration": "Вибрация", "Vibration: Off": "Вибрация: выкл", "Remap buttons": "Назначить кнопки",
    "Test vibration": "Проверить вибрацию", "Restore controller defaults": "Геймпад по умолчанию", "Restore default layout": "Раскладка по умолчанию",
    "No controller connected": "Геймпад не подключён", "Controller": "Геймпад", "Enable or disable controller input.": "Включить или выключить геймпад.",
    "Adjust how fast the right stick turns the camera.": "Скорость поворота камеры правым стиком.",
    "Adjust how fast the right stick looks up and down.": "Скорость обзора вверх-вниз правым стиком.", "Invert look": "Инверсия обзора",
    "Reverse vertical camera movement on the right stick.": "Обратить вертикальный обзор правым стиком.",
    "Set how far a stick must move before it responds.": "Насколько нужно отклонить стик, чтобы он сработал.",
    "Adjust controller rumble strength.": "Сила вибрации геймпада.", "Choose a controller input for each action.": "Кнопка геймпада для каждого действия.",
    "Play a short rumble on the connected controller.": "Короткая вибрация на подключённом геймпаде.",
    "Reset controller settings and bindings.": "Сбросить настройки и кнопки геймпада.", "Reset controller bindings to the default layout.": "Вернуть кнопки по умолчанию.",
    "Assign a different controller input to this action.": "Назначить этому действию другую кнопку геймпада.",
    "Shows the currently detected controller.": "Обнаруженный геймпад.", "Testing vibration": "Проверка вибрации", "Vibration is off": "Вибрация выключена",
    "Press a button/trigger.": "Нажмите кнопку или курок.", "or Esc cancels.": "или Esc - отмена.", "Default layout restored": "Раскладка по умолчанию восстановлена",
    "Navigate": "Выбор", "Choose": "Выбрать", "Assign": "Назначить", "Button assigned": "Кнопка назначена", "Select": "Выбор", "Confirm": "Подтвердить",
    "Use / select": "Использовать / выбрать", "Resume": "Продолжить", "Controller disconnected": "Геймпад отключён",
    "Vibration is unavailable on this controller connection": "Вибрация недоступна при таком подключении геймпада",
    # volume
    "Sound Effects": "Звуковые эффекты", "Disc Music": "Музыка с диска", "Spatial audio: Headphones": "Объёмный звук: наушники",
    "Spatial audio: Stereo": "Объёмный звук: стерео", "Spatial audio": "Объёмный звук",
    "Adjust the volume of effects, weapons, and menu sounds.": "Громкость эффектов, оружия и звуков меню.",
    "Adjust the volume of the original soundtrack.": "Громкость оригинальной музыки.",
    "Switch between headphone spatial audio and stereo.": "Объёмный звук для наушников или стерео.", "Audio device could not start": "Не удалось запустить звуковое устройство",
    # graphics
    "Display: Windowed": "Экран: в окне", "Display: Borderless fullscreen": "Экран: окно без рамки", "Display: Fullscreen": "Экран: полноэкранный",
    "Resolution": "Разрешение", "Rendering: Full resolution": "Отрисовка: полное разрешение", "Rendering: Performance": "Отрисовка: производительность",
    "Graphics API": "Графический API", "Software": "Программный", "Field of view": "Поле зрения", "degrees": "градусов", "Aspect ratio": "Соотношение сторон",
    "Frame rate": "Частота кадров", "Frame rate: Unlimited": "Частота кадров: без ограничения", "Vertical sync: On": "Верт. синхронизация: вкл",
    "Vertical sync: Off": "Верт. синхронизация: выкл", "Antialiasing: Off (GPU only)": "Сглаживание: выкл (только GPU)", "Antialiasing": "Сглаживание",
    "Antialiasing: Off": "Сглаживание: выкл", "Monitor": "Монитор", "Primary display": "Основной монитор",
    "Texture filtering: Nearest (software)": "Фильтрация текстур: без фильтрации (программная)", "Texture filtering: Bilinear": "Фильтрация текстур: билинейная",
    "Texture filtering: Nearest (original)": "Фильтрация текстур: без фильтрации (как в оригинале)",
    "Performance display: On (F10)": "Счётчик кадров: вкл (F10)", "Performance display: Off (F10)": "Счётчик кадров: выкл (F10)",
    "Crosshair: Off": "Прицел: выкл", "Crosshair: Static": "Прицел: статичный", "Crosshair: Reactive": "Прицел: живой", "Crosshair": "Прицел",
    "Display": "Экран", "Switch between windowed, borderless fullscreen, and fullscreen.": "В окне, окно без рамки или полный экран.",
    "Choose the game's display resolution.": "Разрешение экрана игры.", "Rendering": "Отрисовка",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "Полное разрешение или облегчённая отрисовка для производительности.",
    "Choose a renderer. Restart the game to apply the change.": "Выберите отрисовщик. Изменение вступит в силу после перезапуска.",
    "Adjust how much of the world is visible. HUD size stays the same.": "Сколько мира видно на экране. Размер интерфейса не меняется.",
    "Choose the shape of the gameplay area.": "Форма игровой области.", "Set a maximum frame rate or allow unlimited FPS.": "Предел частоты кадров или без ограничения.",
    "Vertical sync": "Вертикальная синхронизация", "Sync presentation to the monitor to reduce tearing.": "Синхронизация с монитором против разрывов кадра.",
    "Smooth geometry edges with MSAA on a GPU renderer.": "Сглаживание краёв MSAA на видеокарте.", "Choose which monitor displays the game.": "На каком мониторе показывать игру.",
    "Texture filtering": "Фильтрация текстур", "Choose sharp original pixels or smoother bilinear textures.": "Чёткие пиксели оригинала или сглаженные текстуры.",
    "Performance display": "Счётчик кадров", "Show or hide FPS and frame time. You can also press F10.": "Показать частоту и время кадра. Также клавиша F10.",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "Живой: свой прицел у каждого оружия; расходится при стрельбе и движении и краснеет на цели.",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "Билинейной фильтрации нужен DirectX 11, DirectX 12 или Vulkan",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "MSAA нужен DirectX 11, DirectX 12 или Vulkan",
    "Restart the game to apply the graphics API.": "Перезапустите игру, чтобы сменить графический API.",
    "Display mode unavailable. Using borderless fullscreen.": "Этот режим экрана недоступен. Используется окно без рамки.",
    # save slots and confirmations
    "No": "Нет", "Yes": "Да", "Slot": "Ячейка", "- Empty": "- пусто", "- Level": "- уровень", "This slot is empty.": "Эта ячейка пуста.",
    "No valid progress save is available.": "Нет подходящего сохранения.", "Could not save to this slot.": "Не удалось сохранить в эту ячейку.",
    "Load campaign progress and equipment from this slot.": "Загрузить прогресс и снаряжение из этой ячейки.",
    "Save the next mission and your carried equipment to this slot.": "Сохранить следующее задание и снаряжение в эту ячейку.",
    "Replace the current mission and choose a difficulty for a new campaign.": "Заменить текущее задание и выбрать сложность новой кампании.",
    "Keep your current campaign.": "Оставить текущую кампанию.", "Restart this mission from its entrance.": "Начать задание с начала.",
    "Keep playing from your current position.": "Продолжить с текущего места.",
    "Close the game. Progress since your last save will be lost.": "Закрыть игру. Прогресс после последнего сохранения будет потерян.",
    "Cancel and return to the previous screen.": "Отмена и возврат на предыдущий экран.",
    "Close the map and return to the game.": "Закрыть карту и вернуться в игру.",
    # mission objectives (pause screen)
    "Eggs": "Яйца", "Facehuggers": "Лицехваты", "Chestbursters": "Грудоломы", "Bambi aliens": "Чужие-бэмби", "Warriors": "Воины", "Queen": "Королева",
    "Ceiling aliens": "Чужие на потолке", "Colonists": "Колонисты", "Guards": "Охранники", "Soldiers": "Солдаты", "Synthetics": "Синтетики",
    "Handlers": "Укротители", "Explosive barrels": "Взрывоопасные бочки", "Crates": "Ящики", "Reinforced barricades": "Укреплённые баррикады",
    "Control panels": "Панели управления", "Doors unlocked": "Двери открыты", "Lifts activated": "Лифты запущены", "ID tags": "Жетоны",
    "Objective type": "Тип цели", "Complete the mission objectives and reach the extraction point.": "Выполните цели задания и доберитесь до точки эвакуации.",
    "Mission objectives incomplete — press B": "Цели задания не выполнены - нажмите B", "Extraction complete": "Эвакуация завершена",
    # pickups and messages (the game's own, and ours)
    "Seismic charges": "Сейсмические заряды", "Battery": "Батарея", "Night vision goggles": "Очки ночного видения",
    "9mm ammunition clip": "Обойма 9 мм", "Shotgun cartridges": "Патроны к дробовику", "Pulse rifle clip": "Магазин импульсной винтовки",
    "Grenades": "Гранаты", "Flamethrower fuel": "Топливо для огнемёта", "Flamethower fuel": "Топливо для огнемёта",
    "Smartgun ammunition": "Патроны к смартгану", "Identity tag": "Жетон", "Hypo pack": "Аптечка-шприц", "Hypo Pack": "Аптечка-шприц",
    "Acid vest": "Кислотостойкий жилет", "Body suit": "Защитный костюм", "Medikit": "Аптечка", "MediKit": "Аптечка", "DermPatch": "Дермопластырь",
    "Boots": "Ботинки", "Protective boots": "Защитные ботинки", "Adrenaline": "Адреналин", "Adreneline burst": "Выброс адреналина",
    "Shoulder lamp": "Наплечный фонарь", "Shoulder Lamp": "Наплечный фонарь", "Night Vision": "Ночное видение", "Item": "Предмет", "none": "нет",
    "Steam valve closed": "Паровой клапан закрыт", "Flame jet shut down": "Огненная струя перекрыта", "Invalid level action": "Недопустимое действие",
    "Power or another switch is required": "Нужно питание или другой переключатель", "Battery required": "Нужна батарея",
    "Panel already activated": "Панель уже включена", "Lift requires another switch": "Лифту нужен другой переключатель",
    "This level mechanism is not integrated yet": "Этот механизм уровня пока не работает", "No action linked to this panel": "Панель ни к чему не подключена",
    "Panel activated": "Панель включена", "Panel inactive": "Панель не работает", "Door activated": "Дверь открыта", "Door powered up": "Питание двери включено",
    "Door locked": "Дверь заперта", "Lift activated": "Лифт запущен", "Activate the linked power or battery panel": "Включите связанную панель питания или батареи",
    "Shoulder lamp recharged.": "Наплечный фонарь заряжен.", "No shoulder lamp collected.": "У вас нет наплечного фонаря.",
    "Auto Mapper not collected in this level": "Автокарта на этом уровне не найдена", "No ammo available": "Нет патронов",
    "rounds available": "патронов", "No pulse rifle grenades": "Нет гранат к импульсной винтовке", "No seismic charges": "Нет сейсмических зарядов",
    "Lethal surface": "Смертельная поверхность", "Molten surface damage": "Урон от расплава", "Corrosive surface damage": "Урон от кислоты",
    "Restarted": "Заново", "Resumed gameplay": "Игра продолжена", "Achievement unlocked": "Достижение получено", "ALARM": "ТРЕВОГА",
    "Enter: mission assessment": "Enter: итоги задания",
    # briefing screen
    "Mission brief": "Сводка задания", "Incoming data transfer ...": "Приём данных ...", "Reveal briefing": "Показать сводку",
    "Hit Enter to Continue...": "Нажмите Enter, чтобы продолжить...", "Loading data": "Загрузка данных", "Game Over": "Игра окончена",
    # HUD and debug line
    "Health": "Здоровье", "Armor": "Броня", "RELOADING": "ПЕРЕЗАРЯДКА", "Live enemies": "Живых врагов",
    # survival notices and results
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "ДВЕ КОРОЛЕВЫ УБИТЫ - СБРОШЕНЫ ПРИПАСЫ",
    "THE QUEEN DESCENDS FROM HER THRONE.": "КОРОЛЕВА СПУСКАЕТСЯ С ТРОНА.", "THE QUEEN IS AGITATED.": "КОРОЛЕВА ВОЛНУЕТСЯ.",
    "THE QUEEN IS LIVID.": "КОРОЛЕВА В ЯРОСТИ.", "THE QUEEN IS NOT PLEASED.": "КОРОЛЕВА НЕДОВОЛЬНА.", "Overrun": "Смяты",
    "Could not save Survival run history.": "Не удалось сохранить историю выживания.", "LAST LIFE": "ПОСЛЕДНЯЯ ЖИЗНЬ",
    "QUEEN'S REVENGE!": "МЕСТЬ КОРОЛЕВЫ!", "LEVEL CLEARED": "УРОВЕНЬ ЗАЧИЩЕН", "ALL FIVE QUEENS DEFEATED": "ВСЕ ПЯТЬ КОРОЛЕВ УБИТЫ",
    "EVERY WAVE SURVIVED": "ВСЕ ВОЛНЫ ПЕРЕЖИТЫ", "THE QUEEN IS DEAD": "КОРОЛЕВА МЕРТВА", "(UNSCORED)": "(БЕЗ СЧЁТА)",
    "Score": "Счёт", "Kills": "Убийства", "Time": "Время", "Accuracy": "Меткость",
    # extermination
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "Когда Кладки яиц будут зачищены - все чужие, все жетоны - лифт на выходе спустит отряд в Логово Королевы. Там ждёт смартган. Убейте Королеву.",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "ЛОГОВО КОРОЛЕВЫ - БЕРИТЕ СМАРТГАН И ОТКРЫВАЙТЕ ОГОНЬ",
    "CREW ARCHIVES": "АРХИВ ЭКИПАЖА", "QUARANTINE LOCKERS": "КАРАНТИННЫЕ ШКАФЧИКИ", "RELAY CONTROL": "УПРАВЛЕНИЕ РЕЛЕ",
    "COOLANT MONITORING": "КОНТРОЛЬ ОХЛАДИТЕЛЯ", "DEPARTURE LOUNGE": "ЗАЛ ОТПРАВЛЕНИЯ", "SHUTTLE SECURITY": "ОХРАНА ШАТТЛА",
    "RECOVER ALL ID TAGS FIRST": "СНАЧАЛА СОБЕРИТЕ ВСЕ ЖЕТОНЫ", "CLEAR THE DECK FIRST": "СНАЧАЛА ЗАЧИСТИТЕ ПАЛУБУ",
    "DEFEAT THE QUEEN BEFORE BOARDING": "УБЕЙТЕ КОРОЛЕВУ ДО ПОСАДКИ", "CREW ID TAG RECOVERED": "ЖЕТОН ЭКИПАЖА НАЙДЕН",
    "RECOVER THIS AREA'S ID TAGS FIRST": "СНАЧАЛА СОБЕРИТЕ ЖЕТОНЫ ЭТОЙ ЗОНЫ", "CLEAR THIS AREA FIRST": "СНАЧАЛА ЗАЧИСТИТЕ ЭТУ ЗОНУ",
    "REVIVING HANDLER": "ПОДНИМАЕМ УКРОТИТЕЛЯ", "HANDLER": "УКРОТИТЕЛЬ", "IS BACK ON THEIR FEET": "СНОВА НА НОГАХ",
    "- ACCESS GRANTED": "- ДОСТУП ОТКРЫТ", "ACCESS GRANTED": "ДОСТУП ОТКРЫТ", "THE QUEEN IS DEAD - EXTRACTION INBOUND": "КОРОЛЕВА МЕРТВА - ЭВАКУАЦИЯ В ПУТИ",
    "EXTERMINATION COMPLETE - SHUTTLE AWAY": "ИСТРЕБЛЕНИЕ ЗАВЕРШЕНО - ШАТТЛ УЛЕТАЕТ", "KILL THE QUEEN": "УБЕЙТЕ КОРОЛЕВУ",
    "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "ВОЗЬМИТЕ СМАРТГАН - ЗАТЕМ УБЕЙТЕ КОРОЛЕВУ",
    "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "ПАЛУБА ЗАЧИЩЕНА - К ЛИФТУ В ЛОГОВО КОРОЛЕВЫ",
    "DECK CLEAR - TO THE EXIT ELEVATOR": "ПАЛУБА ЗАЧИЩЕНА - К ЛИФТУ НА ВЫХОД",
    "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "ЖЕТОНЫ ЗОНЫ СОБРАНЫ - К ЛИФТУ", "(THIS AREA)": "(ЭТА ЗОНА)",
    "FACE THE ELEVATOR WALL, USE: BACK TO": "ВСТАНЬТЕ ЛИЦОМ К СТЕНЕ ЛИФТА, ИСПОЛЬЗОВАТЬ: НАЗАД В", "USE: OPEN": "ИСПОЛЬЗОВАТЬ: ОТКРЫТЬ",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "ВНУТРИ ЖЕТОН: РАССТРЕЛЯЙТЕ ЯЩИК", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "ВНУТРИ ЖЕТОН: РАССТРЕЛЯЙТЕ ШКАФЧИК",
    "USE: SEARCH BOX": "ИСПОЛЬЗОВАТЬ: ОБЫСКАТЬ ЯЩИК", "USE: SEARCH LOCKER": "ИСПОЛЬЗОВАТЬ: ОБЫСКАТЬ ШКАФЧИК", "USE: TAKE TAG": "ИСПОЛЬЗОВАТЬ: ВЗЯТЬ ЖЕТОН",
    "DOWN - HOLD USE TO REVIVE": "РАНЕН - УДЕРЖИВАЙТЕ «ИСПОЛЬЗОВАТЬ», ЧТОБЫ ПОДНЯТЬ", "DEFEAT THE QUEEN": "УБЕЙТЕ КОРОЛЕВУ",
    # photo mode and replays
    "Photo mode": "Фоторежим", "PHOTO MODE - Press H to hide guides, Enter to capture": "ФОТОРЕЖИМ - H: скрыть подсказки, Enter: снимок",
    "Photo saved": "Снимок сохранён", "Could not save screenshot": "Не удалось сохранить снимок", "- Paused (click to capture mouse)": "- Пауза (щёлкните, чтобы захватить мышь)",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "ПОВТОР НА ПАУЗЕ   Пробел: продолжить   P: фоторежим   Esc: выход",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "ПОВТОР   Пробел: пауза   P: фоторежим   Esc: выход",
    "Roll": "Крен", "Speed": "Скорость", "Filter": "Фильтр", "Torch": "Фонарь", "Grid": "Сетка", "Off": "Выкл", "Thirds": "Трети",
    "Depth of field": "Глубина резкости", "Depth of field: Off": "Глубина резкости: выкл", "Focus: centre of frame": "Фокус: центр кадра",
    "Capture": "Снимок", "Camera Speed": "Скорость камеры", "Grid: Off": "Сетка: выкл", "Grid: Rule of Thirds": "Сетка: правило третей",
    "Grid: Crosshair & Frame": "Сетка: перекрестие и рамка", "Studio Fill Light: ON": "Студийный свет: ВКЛ", "Studio Fill Light: OFF": "Студийный свет: ВЫКЛ",
    "Camera Roll Reset": "Крен камеры сброшен", "Reset roll": "Сбросить крен", "Normal": "Обычный", "Noir (B&W)": "Нуар (ч/б)",
    "Motion Tracker (Phosphor)": "Детектор движения (люминофор)", "Surveillance (CCTV)": "Наблюдение (камера)", "Hive Amber": "Янтарь улья",
    "Sepia": "Сепия", "Predator Tint": "Оттенок Хищника", "Noir": "Нуар", "Phosphor": "Люминофор", "CCTV": "Камера",
    "Sticks Fly / Look": "Стики: полёт / обзор", "Down / Up": "Вниз / вверх",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD полёт   Пробел/C вверх/вниз   Z/X крен   R сброс   [ ] зум",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F фильтр   G сетка   L фонарь   . шаг   , / ГРИП   Alt ползунок мышью",
    "H Hide UI   Enter Capture   Esc Exit": "H скрыть   Enter снимок   Esc выход",
    # survival skulls
    "Acid Skull": "Череп кислоты", "Crippled Skull": "Череп калеки", "Broken Visor Skull": "Череп разбитого визора",
    "Gun Malfunction Skull": "Череп осечки", "Exoskeleton Upgrade Skull": "Череп экзоскелета", "Trigger Finger Skull": "Череп быстрого пальца",
    "Electric Boots Skull": "Череп электроботинок", "Infinite Ammo Skull": "Череп бесконечных патронов",
    "Honey, I Shrunk The Kids Skull": "Череп «Дорогая, я уменьшил детей»", "Rocket Man Skull": "Череп ракетчика", "Last Stand Skull": "Череп последнего рубежа",
    "No Resupply Skull": "Череп без снабжения", "Swarm Skull": "Череп роя", "Chain Reaction Skull": "Череп цепной реакции",
    "Facehugger Party Skull": "Череп вечеринки лицехватов", "Lucky Dip Skull": "Череп лотереи", "Game Over, Man! Skull": "Череп «Игра окончена, чувак!»",
    "Enemy acid deals twice the damage.": "Кислота врагов наносит двойной урон.", "Walk and sprint 25% slower.": "Ходьба и бег на 25% медленнее.",
    "Hides the gameplay HUD.": "Скрывает игровой интерфейс.", "Firing uses twice the normal ammo.": "Стрельба тратит вдвое больше патронов.",
    "Xenos, the Queen, synths and humans have 25% more health.": "У ксеноморфов, Королевы, синтетиков и людей на 25% больше здоровья.",
    "Fire twice as fast.": "Стрельба вдвое быстрее.", "Walk and sprint twice as fast.": "Ходьба и бег вдвое быстрее.",
    "Infinite ammo, charges and grenades.": "Бесконечные патроны, заряды и гранаты.",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "Некоторые враги кажутся вдвое меньше или больше. Хитбоксы прежние.",
    "Every gun fires grenades using its own ammo.": "Любое оружие стреляет гранатами за свои патроны.",
    "You have one life for the entire run.": "Одна жизнь на весь забег.",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "Тайники полны с начала и не пополняются. Враги по-прежнему роняют добычу.",
    "25% more Xenos per wave. The active enemy limit stays the same.": "На 25% больше ксеноморфов в волне. Предел врагов на поле прежний.",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "Бочки и убийства гранатами с шансом 50% вызывают второй взрыв.",
    "Some Xenos are replaced by facehuggers each wave.": "В каждой волне часть ксеноморфов заменяют лицехваты.",
    "Each wave equips a random weapon you own and gives you ammo for it.": "Каждая волна даёт в руки случайное ваше оружие и патроны к нему.",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "Враги наносят двойной урон. Счёт x20 вместе с черепом экзоскелета.",
    # achievement names (the rest are built below)
    "Hicks would approve...": "Хикс бы одобрил...", "Relight my Fire...": "Зажги мой огонь...", "10x24mm caseless action.": "10x24 мм, безгильзовые.",
    "Time for Payback!": "Время расплаты!", "This thing is crap!": "Эта штука - отстой!", "Eat that!": "Получай!", "Let it burn!": "Пусть горит!",
    "Colonial Marines' finest!": "Лучшие из колониальных морпехов!", "There's nothing left of 'em!": "От них ничего не осталось!",
    "Nothing can phase me!": "Меня ничто не берёт!", "Tough as old boots!": "Крепкий, как старые ботинки!",
    "I'll never get that time back...": "Этого времени мне уже не вернуть...", "Red... or white gloop mist": "Красный... или белый туман",
    "Green mush everywhere!": "Везде зелёная каша!", "Well done you.": "Ну ты молодец.", "Hold the line!": "Держать строй!",
    "Hive cleaned out.": "Улей вычищен.", "Into the furnace.": "В печь.", "Forged in acid.": "Закалён в кислоте.", "Nobody home...": "Никого нет дома...",
    "Scrap the lot of 'em!": "На металлолом их всех!", "Not a scratch.": "Ни царапины.", "Tour of duty.": "Служба.", "Skull and bones.": "Череп и кости.",
    "Last Marine standing.": "Последний морпех.", "Better together.": "Вместе лучше.", "Bug stomper.": "Давилка жуков.",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "Найдите дробовик: секция 1, уровень 1 (Вход)",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "Найдите огнемёт: секция 1, уровень 2 (Внешний комплекс)",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "Найдите импульсную винтовку: секция 1, уровень 4 (Медлаборатория)",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "Найдите смартган: секция 2, уровень 4 (Свинцовый цех)",
    "Kill 50 enemies with the Pistol (resets upon death)": "Убейте 50 врагов из пистолета (сброс при смерти)",
    "Kill 100 enemies with the Shotgun (resets upon death)": "Убейте 100 врагов из дробовика (сброс при смерти)",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "Убейте 75 врагов из огнемёта (сброс при смерти)",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "Убейте 200 врагов из импульсной винтовки (сброс при смерти)",
    "Kill 150 enemies with the Smartgun (resets upon death)": "Убейте 150 врагов из смартгана (сброс при смерти)",
    "Reach 400 health or more": "Наберите 400 здоровья или больше", "Reach 200 armour": "Наберите 200 брони",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "Убейте 10 ксеноморфов-воинов из пистолета (сброс при смерти)",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "Убейте 15 солдат Компании, синтетиков или укротителей из дробовика (сброс при смерти)",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "Убейте 30 лицехватов или грудоломов из смартгана (сброс при смерти)",
    "Finish off an Alien Queen using the Pistol": "Добейте Королеву чужих из пистолета",
    "Survive 5 waves in the Colony Hive": "Переживите 5 волн в Улье колонии", "Win the Colony Hive: all 10 waves and the Queen": "Победите в Улье колонии: все 10 волн и Королева",
    "Survive 5 waves in the Foundry Lair": "Переживите 5 волн в Логове литейной", "Win the Foundry Lair: all 10 waves and the Queen": "Победите в Логове литейной: все 10 волн и Королева",
    "Survive 5 waves in the Derelict Lair": "Переживите 5 волн в Логове корабля", "Win the Derelict Lair: all 10 waves and the Queen": "Победите в Логове корабля: все 10 волн и Королева",
    "Win a Survival arena without losing a life": "Победите на арене выживания, не потеряв ни одной жизни",
    "Win all three Survival arenas": "Победите на всех трёх аренах выживания",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "Победите на арене с 3 или более черепами на очки",
    "Win a Survival arena with the Last Stand Skull on": "Победите на арене с черепом последнего рубежа",
    "Win a Survival arena in online co-op (not yet available)": "Победите на арене в сетевой игре (пока недоступно)",
    "Kill 250 enemies in one Survival run": "Убейте 250 врагов за один забег",
    # the program's own text (menus and screens of the original)
    "Start game": "Начать игру", "Load game": "Загрузить игру", "Display credits": "Авторы", "Camera sway": "Покачивание камеры",
    "Enter password": "Ввести пароль", "Controller options": "Настройки геймпада", "Music volume": "Громкость музыки",
    "Sound effects volume": "Громкость эффектов", "Video Mode": "Видеорежим", "Gimme weapons:": "Дай оружие:", "Secrets:": "Тайники:",
    "Mission:": "Задание:", "Aliens:": "Чужие:", "Game Saved": "Игра сохранена", "SELECT CONTROL METHOD": "ВЫБЕРИТЕ УПРАВЛЕНИЕ",
    "EXIT GAME": "ВЫХОД ИЗ ИГРЫ", "CDDA VOLUME": "ГРОМКОСТЬ МУЗЫКИ", "SFX VOLUME": "ГРОМКОСТЬ ЭФФЕКТОВ", "ARE YOU SURE ?": "ВЫ УВЕРЕНЫ?",
    "* Loading data *": "* Загрузка данных *", "Music": "Музыка", "SFX": "Эффекты", "Quit": "Выйти", "Accept": "Принять", "Delete": "Удалить",
    "NO": "НЕТ", "YES": "ДА", "None": "Нет", "Alien Trilogy save games": "Сохранения Alien Trilogy",
}

UI.update({
    "Auto": "Авто", "Empty": "Пусто", "Left stick": "Левый стик", "Right stick": "Правый стик", "D-pad up": "Крестовина вверх",
    "D-pad down": "Крестовина вниз", "D-pad left": "Крестовина влево", "D-pad right": "Крестовина вправо",
    "Save anywhere: On": "Сохранение где угодно: вкл", "Save anywhere: Off": "Сохранение где угодно: выкл", "Save anywhere": "Сохранение где угодно",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "Сохраняйтесь и загружайтесь в кампании когда угодно через меню паузы (F5 - сохранить, F8 - загрузить). «Выкл» - как в оригинале.",
    "Progress not saved": "Прогресс не сохранён", "Continue without saving": "Продолжить без сохранения",
    "Your progress is not saved. Quitting before your next save loses this mission.": "Прогресс не сохранён. Если выйти до следующего сохранения, это задание придётся пройти заново.",
    "Save State": "Сохранить состояние", "Load State": "Загрузить состояние", "Save the game exactly as it is now.": "Сохранить игру в точности как сейчас.",
    "Return to a moment you saved.": "Вернуться к сохранённому моменту.", "Save the game exactly as it is now to this slot.": "Сохранить игру как сейчас в эту ячейку.",
    "Return to the moment saved in this slot.": "Вернуться к моменту из этой ячейки.", "Save anywhere is off (Options)": "Сохранение где угодно выключено (Настройки)",
    "Save states are for the solo campaign only": "Сохранение состояния - только в одиночной кампании", "Cannot save now": "Сейчас сохранить нельзя",
    "Cannot save while dead": "Нельзя сохраниться мёртвым", "Cannot save with a facehugger attached": "Нельзя сохраниться с лицехватом на лице",
    "This slot has no save state": "В этой ячейке нет сохранения", "This save state is from another version of the game": "Это сохранение от другой версии игры",
    "This save state is damaged": "Это сохранение повреждено", "This file is not a save state": "Это не файл сохранения",
    "The saved mission is not installed": "Сохранённое задание не установлено", "This save state is from a different map": "Это сохранение с другой карты",
    "Hit vibration: Off": "Вибрация при ранении: выкл", "Hit vibration: Light": "Вибрация при ранении: слабая",
    "Hit vibration: Strong": "Вибрация при ранении: сильная", "Hit vibration": "Вибрация при ранении",
    "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.":
        "Вибрация при ранении: «сильная» зависит от урона, «слабая» - короткий толчок.",
    "HD textures: On": "HD-текстуры: вкл", "HD textures: Off": "HD-текстуры: выкл", "HD textures": "HD-текстуры", "HD Texture Pack": "Пакет HD-текстур",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "Пакет HD-текстур от ElectronicRave из папки textures. Нужен рендер на GPU. «Выкл» оставляет оригинальные текстуры.",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "Для HD-текстур нужен DirectX 11, DirectX 12 или Vulkan",
    "Free look: On": "Свободный обзор: вкл", "Free look: Off": "Свободный обзор: выкл", "Free look": "Свободный обзор", "Look (hold)": "Обзор (удерживать)",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "Смотреть вверх и вниз мышью или правым стиком. «Выкл» — как в оригинале: удерживайте «Обзор» и нажимайте вперёд/назад.",
    "CRT filter: Off": "CRT-фильтр: выкл",
    "CRT filter: Game": "CRT-фильтр: игра",
    "CRT filter: Map": "CRT-фильтр: карта",
    "CRT filter: Both": "CRT-фильтр: оба",
    "CRT filter": "CRT-фильтр",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "Строки развёртки и мягкие края кинескопа поверх игры, карты или обоих, как на старом телевизоре.",
    "Draw distance: Original": "Дальность прорисовки: как в оригинале",
    "Draw distance: Far": "Дальность прорисовки: дальше",
    "Draw distance: Farther": "Дальность прорисовки: ещё дальше",
    "Draw distance: Farthest": "Дальность прорисовки: максимум",
    "Draw distance": "Дальность прорисовки",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "Насколько далеко уровни остаются освещёнными, прежде чем уйти в темноту. «Как в оригинале» — короткое затемнение оригинальной игры.",
    "Always run: On": "Всегда бежать: вкл",
    "Always run: Off": "Всегда бежать: выкл",
    "Always run": "Всегда бежать",
    "Run without holding Sprint. Holding Sprint then walks instead.": "Бег без удержания «Бег». Если удерживать «Бег», персонаж идёт шагом.",
    "Enemy flinching: Original": "Оглушение врагов: как в оригинале",
    "Enemy flinching: Reduced": "Оглушение врагов: меньше",
    "Enemy flinching": "Оглушение врагов",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "«Меньше»: враги вздрагивают от одного попадания из четырёх, а не от каждого, и непрерывный огонь их больше не обездвиживает. Урон не меняется.",
    "Mouse 4": "Кнопка мыши 4",
    "Mouse 5": "Кнопка мыши 5",
    "Wheel up": "Колесо вверх",
    "Wheel down": "Колесо вниз",
    "Restart Mission": "Начать задание заново",
    "Start this mission again from its entrance, with the equipment you brought into it.": "Начать задание с начала, со снаряжением, с которым вы в него вошли.",
    "Scroll the briefing with Up/Down or the mouse wheel.": "Прокручивайте брифинг клавишами вверх/вниз или колёсиком мыши.",
    "Record replays: On": "Запись повторов: вкл",
    "Record replays: Off": "Запись повторов: выкл",
    "Record replays": "Запись повторов",
    "Delete Replay": "Удалить повтор",
    "Delete All Replays": "Удалить все повторы",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "Записывать каждую миссию и забег «Выживания», чтобы смотреть их на этой странице. «Выкл» экономит место на диске.",
    "Delete this replay for good. Its screenshots are kept.": "Удалить этот повтор навсегда. Его скриншоты останутся.",
    "Keep this replay.": "Оставить этот повтор.",
    "Delete every replay for good. Screenshots are kept.": "Удалить все повторы навсегда. Скриншоты останутся.",
    "Keep your replays.": "Оставить повторы.",
    "Replay deleted": "Повтор удалён",
    "All replays deleted": "Все повторы удалены",
    "The replay could not be deleted": "Не удалось удалить повтор",
    "Weapon switch: Original": "Смена оружия: как в оригинале",
    "Weapon switch: Fast": "Смена оружия: быстрая",
    "Weapon switch": "Смена оружия",
    "Level fades: On": "Затемнения уровня: вкл",
    "Level fades: Off": "Затемнения уровня: выкл",
    "Level fades": "Затемнения уровня",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "«Как в оригинале» — оружие опускается из виду, затем поднимается следующее. «Быстрая» — сразу.",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "Плавное появление в начале уровня и разворот в лифте при затемнении на выходе. «Выкл» — загрузка сразу.",
    "Brightness": "Яркость", "# (original)": "# (оригинал)",
    "Contrast": "Контраст",
    "Gamma": "Гамма",
    "Highlights": "Света",
    "Midtones": "Полутона",
    "Shadows": "Тени",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "Усиливает или смягчает разницу между тёмным и светлым. 0 — как в оригинале.",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "Поднимает или опускает середину диапазона, не трогая чёрное и белое. 0 — как в оригинале.",
    "Brighten or dim the lightest parts. 0 is the original.": "Осветляет или приглушает самые светлые участки. 0 — как в оригинале.",
    "Brighten or dim the middle shades. 0 is the original.": "Осветляет или приглушает полутона. 0 — как в оригинале.",
    "Lift or deepen the darkest parts. 0 is the original.": "Поднимает или углубляет самые тёмные участки. 0 — как в оригинале.",
    "Keep these settings and return to Graphics.": "Сохранить настройки и вернуться в «Графику».",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "Яркость, контраст, гамма, света, полутона и тени — игра видна вживую, пока вы их меняете.",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "Делает уровни светлее или темнее. 5 — как в оригинале; интерфейс не меняется.",
    "Reload": "Перезарядка",
    "Damage flash: On": "Вспышка при ранении: вкл", "Damage flash: Off": "Вспышка при ранении: выкл", "Damage flash": "Вспышка при ранении",
    "Flash the edges of the screen red when you are hurt. Off keeps the original look.":
        "Края экрана вспыхивают красным, когда вас ранят. «Выкл» - как в оригинале.",
})

# Lines with numbers in them (# stands for each number, in order).
COUNTED = {
    "NEXT WAVE IN #": "СЛЕДУЮЩАЯ ВОЛНА ЧЕРЕЗ #", "WAVE #/#": "ВОЛНА #/#", "ENEMIES #": "ВРАГОВ #", "LIVES #": "ЖИЗНИ #",
    "SCORE #": "СЧЁТ #", "# WAVES, # LIVES": "# ВОЛН, # ЖИЗНЕЙ", "# LIVES LEFT": "ОСТАЛОСЬ ЖИЗНЕЙ: #", "XENOS LEFT #": "КСЕНОМОРФОВ ОСТАЛОСЬ: #",
    "CREW ID TAGS # / #": "ЖЕТОНЫ ЭКИПАЖА # / #", "Section # Level #": "Секция # уровень #", "Section # - Level #": "Секция # - уровень #",
    "Section # Supply Drop #": "Секция #, сброс припасов #", "# batteries available": "Доступно батарей: #",
    "Batteries #": "Батареи #", "Kills #": "Убийства #", "# Available": "Доступно: #", "Ammunition #": "Боеприпасы #",
    "Ammunition #   Clips #": "Боеприпасы #   Обоймы #", "# / #": "# / #", "#/# unlocked": "Получено #/#", "# points": "# очков",
    "Mission: #%": "Задание: #%", "Required: #%": "Нужно: #%", "Track #": "Дорожка #", "Wave #": "Волна #",
    "Extermination level # saved to slot #": "Уровень истребления # сохранён в ячейку #",
    "Alien Trilogy: Remastered v#-beta": "Alien Trilogy: Remastered v#-beta",
    "# degrees": "# градусов", "State saved to slot #": "Состояние сохранено в ячейку #", "State loaded from slot #": "Состояние загружено из ячейки #", "Slot #": "Ячейка #", "Slot # - Empty": "Ячейка # - пусто", "Slot # - Level #": "Ячейка # - уровень #",
}
# Page titles (the menu shows its page's name in capitals).
TITLES = {
    "OPTIONS": "НАСТРОЙКИ", "GRAPHICS": "ГРАФИКА", "VOLUME": "ГРОМКОСТЬ", "CONTROLS": "УПРАВЛЕНИЕ", "CONTROLLER": "ГЕЙМПАД",
    "CONTROLLER-BINDINGS": "КНОПКИ ГЕЙМПАДА", "DIFFICULTY": "СЛОЖНОСТЬ", "NEW-DIFFICULTY": "СЛОЖНОСТЬ", "SURVIVAL": "ВЫЖИВАНИЕ",
    "COOP": "КООПЕРАТИВ", "COOP-LOBBY": "ЛОББИ", "COOP-PAUSE": "ПАУЗА", "COOP-SCORES": "СЧЁТ", "COOP-RESULTS": "ИТОГИ",
    "STATS": "СТАТИСТИКА", "ACHIEVEMENTS": "ДОСТИЖЕНИЯ", "UNLOCKED ACHIEVEMENTS": "ПОЛУЧЕННЫЕ ДОСТИЖЕНИЯ", "REPLAYS": "ПОВТОРЫ",
    "COLONY ISOLATION": "ИСТРЕБЛЕНИЕ", "EXTERMINATION LOAD": "ЗАГРУЗКА ИСТРЕБЛЕНИЯ", "EXTERMINATION SAVE": "СОХРАНЕНИЕ ИСТРЕБЛЕНИЯ",
    "LOAD": "ЗАГРУЗКА", "SAVE": "СОХРАНЕНИЕ", "PASSWORD": "ПАРОЛЬ", "CONFIRM": "ВЫХОД", "NEW-CONFIRM": "НОВАЯ ИГРА",
    "RESTART-CONFIRM": "НАЧАТЬ ЗАНОВО?", "CHEATS": "ЧИТЫ", "CREDITS": "АВТОРЫ", "MISSION": "ЗАДАНИЕ", "MAP": "КАРТА",
    "SURVIVAL RESULTS": "ИТОГИ ВЫЖИВАНИЯ", "STATE SAVE": "СОХРАНИТЬ СОСТОЯНИЕ", "STATE LOAD": "ЗАГРУЗИТЬ СОСТОЯНИЕ", "SURVIVAL-HISTORY": "ИСТОРИЯ ВЫЖИВАНИЯ",
}

# The briefings, laid out for the briefing screen (about 40 characters to a line; &1 marks the highlighted words).
BRIEFINGS = {
    "1.1.1": ("Вход", """&0Рекомендуется расчистить вход для
&0десантной группы морпехов: убрать
&0баррикады из ящиков и бочек и
&0уничтожить всех встреченных
&1ксеноморфов&0.
#
&0Учтите: из-за защитной конструкции
&1бочек&0 [для перевозки] ваш 9-мм
&0пистолет их не возьмёт. Найдите
&0другие средства."""),
    "1.1.2": ("Внешний комплекс", """&0Найдите главный распределительный зал
&0и включите все три панели управления.
&0Это откроет путь вглубь колонии.
#
&0Подбирайте &1сейсмические заряды&0 -
&0без них не убрать
&1временные стены&0."""),
    "1.1.3": ("Склад боеприпасов 1", """&0Здесь можно пополнить арсенал, но
&0зависнуть мы можем лишь на &160 секунд&0:
&0этот участок вот-вот самоуничтожится.
#
&0Успейте вооружиться, пока мы вас
&0не забрали."""),
    "1.2.2": ("Комнаты отдыха", """&0Колония отбивается успешно. Но, как
&0мы и опасались, наша &1охрана&0
&0заражена и подлежит уничтожению.
#
&0Включите &1всё освещение&0, уничтожьте
&0всё живое и уходите, чтобы мы могли
&0убрать трупы и подготовить зону
&0к повторному заселению."""),
    "1.3.1": ("Медицинская лаборатория", """&0Ещё один участок колонии заражён
&0полностью.
#
&0Уничтожьте все &1враждебные формы жизни&0,
&0чтобы морпехи вошли, взяли зону под
&0контроль и вынесли подозрительные
&0биообразцы на уничтожение.
#
&0Соберите все &1жетоны&0: так мы убедимся,
&0что ни один образец не вынесли без
&0нашего ведома."""),
    "1.1.4": ("Склад боеприпасов 2", """&0Здесь можно пополнить арсенал, но
&0зависнуть мы можем лишь на &160 секунд&0:
&0этот участок вот-вот самоуничтожится.
#
&0Успейте вооружиться, пока мы вас
&0не забрали."""),
    "1.4.1": ("Гараж", """&0До массового заражения часть
&0колонистов пыталась вывезти образцы
&0ради наживы - якобы по поручению
&0Компании.
#
&0Через гараж проходили все ящики,
&0ввозимые в колонию и вывозимые из неё.
&1Уничтожьте все ящики и их содержимое&0,
&0чтобы этот незаконный промысел
&0не возобновился."""),
    "1.1.5": ("Склад боеприпасов 3", """&0Здесь можно пополнить арсенал, но
&0зависнуть мы можем лишь на &160 секунд&0:
&0этот участок вот-вот самоуничтожится.
#
&0Успейте вооружиться, пока мы вас
&0не забрали."""),
    "1.5.4": ("Нижний ярус атмосферного процессора", """&0Вся эта секция - начало идеального
&0хранилища коконов ксеноморфов и
&0окраина того, что мы считаем
&0гнездом Королевы.
#
&0Раньше сюда сбросили &1синтетиков&0 для
&0защиты колонистов, но, похоже, все
&0колонисты &1заражены&0. &1Синтетики&0 всё
&0ещё охраняют зону. Уберите их, чтобы
&0попасть в логово ксеноморфов."""),
    "1.5.5": ("Мостки охраны", """&0Здесь можно пополнить арсенал. Жар
&0от процессора огромен, двигатели могут
&0заглохнуть. Зависнуть мы можем лишь
&0на &130 секунд&0."""),
    "1.6.1": ("Подвал атмосферного процессора", """&0Найдите всех оставшихся колонистов
&0и заберите их &1жетоны&0, чтобы мы
&0оценили скорость и степень заражения.
#
&0Мы считаем, что эти &1колонисты&0 живы.
&0Настаиваем: тщательно обыщите зону в
&0поисках гнёзд, где могут держать
&0колонистов."""),
    "1.6.2": ("Логово Королевы", """&0Похоже, вы нашли &1Королеву&0.
&0Уничтожьте её, чтобы мы могли
&0вычистить отсюда все следы жизни
&0и снова заселить колонию.
#
&0Удачи."""),
    "2.1.1": ("Жилой блок", """&0Тюрьма захвачена &1новым&0 штаммом
&0ксеноморфов.
#
&0Уничтожьте всё живое и &1найдите
&1тайники с оружием&0, которые
&0запасли бывшие заключённые.
&0Ничто не должно вас остановить."""),
    "2.1.2": ("Столовая", """&0Это зона строгого режима.
&0
&0Все заключённые пропали. Их &1жетоны&0
&0разбросаны по всей секции.
#
&1Соберите&0 все эти &1жетоны&0, чтобы
&0тщательно оценить возможности
&0нового штамма ксеноморфов."""),
    "2.1.3": ("Башня собраний", """&0Нам нужен доступ к &1Центральной
&1башне собраний&0. Из-за возраста и
&0устройства здешних машин многие
&0панели управления подъёмными
&0платформами находятся вдали от
&0самих механизмов.
#
&1Опустите все лифты&0 и &1откройте все
&1двери&0, чтобы открыть свободный
&0доступ во весь комплекс башни."""),
    "2.2.2": ("Свинцовый цех", """&0Эта секция давно осталась без
&0обслуживания, и многие &1газовые трубы
&1под давлением&0, питающие цех,
&0пришли в негодность - войти сюда
&0очень опасно.
#
&0Найдите панели управления подачей
&0газа к &1огненным соплам&0 и &1перекройте
&1поток газа&0."""),
    "2.4.2": ("Туннели и воздуховоды", """&0Нам удалось ненадолго остановить
&0вентиляторы. Проберитесь внутрь
&0и пополните арсенал из тайника
&0заключённых.
#
&0По нашим расчётам, у вас &160 секунд&0."""),
    "2.3.1": ("Добыча и плавка", """&0И снова, по нашим данным, здесь
&0готовили незаконную переправку
&0образцов на Землю ради наживы.
&0Это полностью &1противоречило&0
&0тюремной религии.
#
&1Уничтожьте все ящики&0, в которых
&0могут быть образцы, и всех тварей
&0на вашем пути."""),
    "2.3.2": ("Управление печами", """&0Жар и давление разорвали паровые
&0трубы, и здесь стало очень опасно.
#
&0Проберитесь внутрь, найдите панели
&0управления &1паром&0 и &1перекройте&0 его,
&0чтобы следующая группа прошла
&0без риска."""),
    "2.4.3": ("Туннели и воздуховоды", """&0Нам удалось ненадолго остановить
&0вентиляторы. Проберитесь внутрь
&0и пополните арсенал из тайника
&0заключённых.
#
&0По нашим расчётам, у вас &160 секунд&0."""),
    "2.6.2": ("Литейная форма", """&0Вас сбросят в зону, где обитает
&1собачий штамм&0 ксеноморфов. Он крайне
&0опасен и до сих пор срывал любые
&0попытки взять зону под контроль.
#
&0Проберитесь туда и &1откройте все зоны&0,
&0открыв все &1двери с панелей управления&0
&0в главном зале.
#"""),
    "2.6.3": ("Логово Королевы", """&0Королева найдена. Её нужно
&0уничтожить, если мы хотим снова
&0принимать в тюрьму осуждённых.
#
&1Уничтожьте её&0 и &1её потомство&0, чтобы
&0мы могли всё вычистить и стереть
&0все следы этой твари."""),
    "3.1.1": ("Туннели", """&0Мы считаем, что первое заражение
&0пришло с этого брошенного
&1Костяного корабля&0. Нужно изучить
&0его, чтобы найти источник
&0ксеноморфов на этой планете.
#
&0Используйте биомеханические &1лифты&0 и
&0расчистите путь к главному залу
&0пилота, чтобы мы могли свободно
&0войти и вынести трупы на анализ
&0и последующее уничтожение."""),
    "3.2.1": ("Зал пилота", """&0Из этих залов открыт путь по всему
&0Костяному кораблю. Найдите
&1рабочий шлюз&0, чтобы пройти глубже.
#
&0Отсюда, из центра, нужно взять под
&0контроль каждую секцию корабля,
&0чтобы наши десантные группы
&0могли войти свободно."""),
    "3.3.1": ("Каньоны и катакомбы", """&0Во время прошлой попытки удержать
&0этот участок корабля из неволи
&0сбежали &1собачьи&0 штаммы
&0ксеноморфов.
#
&0Найдите скрытые логова, где они
&0могут прятаться, и &1уничтожьте этих
&1ксеноморфов&0."""),
    "3.2.2": ("Зал пилота", """&0Отлично. Вы вернулись в центральную
&0секцию корабля и открыли &1ещё один
&1шлюз&0.
#
&0Не медлите. Ещё многое нужно взять
&0под контроль, а время не ждёт."""),
    "3.5.1": ("Тайники", """&0Прошлая десантная группа попала
&0в плен и заражена. Найдите этих
&0людей и убейте, чтобы они больше
&0не порождали себе подобных.
#
&0Не забудьте собрать их &1жетоны&0
&0как доказательство, что каждый
&1уничтожен&0."""),
    "3.5.2": ("Неорганика 1", """&0Мы засекли неорганические материалы
&0рядом с зоной, где обитают взрослые
&0ксеноморфы. Похоже, это боеприпасы.
#
&0У вас &145 секунд&0, чтобы пробраться
&0туда и пополнить запасы, прежде чем
&0мы вытащим вас из этой опасной
&0зоны."""),
    "3.2.3": ("Зал пилота", """&0Вы снова входите в &1главный зал&0
&0корабля. Вашими стараниями открыта
&0ещё одна секция, которую можно
&0взять под контроль.
#
&0К сожалению, вы случайно впустили
&0в эти залы &1ксеноморфов&0. Разумно
&1разделаться с ними&0, прежде чем
&0идти дальше."""),
    "3.7.1": ("Спускные лифты", """&0Здесь раньше поставили &1синтетиков&0,
&0чтобы &1отпугивать&0 возможных
&1контрабандистов&0 образцов. Убрать
&0их мы уже не можем. Эти синтетики
&0убивают без предупреждения.
#
&0Изучив данные, мы решили, что Компания
&0переживёт потерю этих... сотрудников.
&1Уберите их&0, чтобы открыть доступ
&0в зону."""),
    "3.5.3": ("Неорганика 2", """&0На Костяном корабле обнаружены ещё
&0неорганические материалы. Мы снова
&0считаем, что это боеприпасы.
#
&0У вас &145 секунд&0, чтобы пробраться
&0туда и пополнить запасы, прежде чем
&0мы вытащим вас из этой опасной
&0зоны."""),
    "3.2.4": ("Зал пилота", """&0Вы снова входите в главный зал
&0корабля. Вашими стараниями открыта
&0ещё одна секция, которую можно
&0взять под контроль. Судя по числу
&0воинов, вы забрались очень глубоко
&0в Костяной корабль."""),
    "3.8.1": ("Кладки яиц", """&0Мы считаем, что вы &1рядом&0 с
&1центральным&0 инкубатором, где
&0хватит яиц, чтобы заразить любую
&0крупную колонию.
#
&1Уничтожьте&0 все &1яйца&0 ради
&0будущего всех, кто окажется в этом
&0бесплодном месте."""),
    "3.2.5": ("Зал пилота", """&0Вы подходите к последним секциям
&1Костяного корабля&0. Осторожно: по
&0нашим сведениям, &1Королева&0
&0строит гнездо.
#
&1Зачистите главный зал&0 от всех
&0угроз, чтобы мы могли забрать
&0мёртвого пилота для изучения."""),
    "3.9.1": ("Логово Королевы", """&0Последнее задание.
#
&0Всё закончится там, где началось.
#
&0Вы &1обязаны&0 победить.
#"""),
}


def main():
    entries = dict(UI)
    for english, russian in {**LEVELS, **ARENAS, **DIFFICULTIES}.items():
        entries.setdefault(english, russian)
    # achievements for each level
    levels = [("1", "1", "Entrance"), ("1", "2", "Outer Complex"), ("1", "3", "Recreation Rooms"), ("1", "4", "Medical Lab"),
              ("1", "5", "Garage"), ("1", "6", "Atmosphere Processor"), ("1", "7", "Atmosphere Basement"), ("1", "8", "Queen's Lair 1"),
              ("2", "1", "Living Quarters"), ("2", "2", "Canteen"), ("2", "3", "Meeting Tower"), ("2", "4", "Leadworks"),
              ("2", "5", "Mining and Smelting"), ("2", "6", "Furnace Controls"), ("2", "7", "Lead Mould"), ("2", "8", "Queen's Lair 2"),
              ("3", "1", "Tunnels"), ("3", "2", "Canyons and Catacombs"), ("3", "3", "Secrets"), ("3", "4", "Drop Lifts"),
              ("3", "5", "Egg Chambers"), ("3", "6", "Queen's Lair 3")]
    for section, level, name in levels:
        ru = LEVELS[name]
        entries[f"Complete Section {section} Level {level}: {name}"] = f"Пройдите секцию {section}, уровень {level}: {ru}"
        entries[f"Complete Section {section} Level {level} ({name}) with 100% kills, secrets and objectives"] = \
            f"Пройдите секцию {section}, уровень {level} ({ru}) на 100%: убийства, тайники и цели"
        for difficulty, ru_difficulty in DIFFICULTIES.items():
            entries[f"Complete Section {section} Level {level} ({name}) on {difficulty} difficulty"] = \
                f"Пройдите секцию {section}, уровень {level} ({ru}) на сложности «{ru_difficulty}»"
    drops = [("1", "1", "Ammunition Dump"), ("1", "2", "Ammunition Dump 2"), ("1", "3", "Ammunition Dump 3"), ("1", "4", "Security Catwalks"),
             ("2", "1", "Tunnels and Ducts 1"), ("2", "2", "Tunnels and Ducts 2"), ("3", "1", "Inorganics 1"), ("3", "2", "Inorganics 2")]
    for section, drop, name in drops:
        entries[f"Find and complete Section {section} Supply Drop {drop}: {name}"] = \
            f"Найдите и пройдите секцию {section}, сброс припасов {drop}: {LEVELS[name]}"
    for english, russian in TITLES.items():
        entries[english] = russian
    for english, russian in COUNTED.items():
        entries[english] = russian
    lines = ["// Alien Trilogy: Remastered - Russian language pack (written for this game; tools/build_russian_pack.py).",
             "// Corrections welcome: edit this file, or the tables in tools/build_russian_pack.py.",
             "@name Русский", "@code ru", ""]
    for english, russian in entries.items():
        lines += [english.replace("\n", "\\n"), "= " + russian.replace("\n", "\\n"), ""]
    for code, (title, body) in BRIEFINGS.items():
        lines += [f"@mission {code}", f"@title {title}"] + body.split("\n") + ["@end", ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"{OUT}: {len(entries)} lines, {len(BRIEFINGS)} briefings")


if __name__ == "__main__":
    main()

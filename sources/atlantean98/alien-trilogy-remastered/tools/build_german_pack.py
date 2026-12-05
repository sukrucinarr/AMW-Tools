"""Write languages/de.txt, the German language pack, from the translations below.

The pack is an ordinary language pack (decompilation/cpp/ExplorerLanguage.h). Umlauts and ß come from the menu font's
own accented letters (and are added to the small font). Lines not translated here stay English.

Usage: python tools/build_german_pack.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "languages" / "de.txt"

LEVELS = {
    "Entrance": "Eingang", "Outer Complex": "Außenkomplex", "Recreation Rooms": "Freizeiträume", "Medical Lab": "Medizinlabor",
    "Medical Laboratory": "Medizinlabor", "Garage": "Garage", "Atmosphere Processor": "Atmosphärenprozessor",
    "Atmosphere Basement": "Atmosphären-Untergeschoss", "Atmosphere Sub-level": "Atmosphären-Unterebene",
    "Atmosphere Sub-Basement": "Atmosphären-Untergeschoss", "Queen's Lair": "Nest der Königin", "Queen's lair": "Nest der Königin",
    "Queens lair": "Nest der Königin", "Queen's Lair 1": "Nest der Königin 1", "Queen's Lair 2": "Nest der Königin 2",
    "Queen's Lair 3": "Nest der Königin 3", "Ammunition Dump": "Munitionslager", "Ammunition Dump 1": "Munitionslager 1",
    "Ammunition Dump 2": "Munitionslager 2", "Ammunition Dump 3": "Munitionslager 3", "Security Catwalks": "Sicherheitsstege",
    "Living Quarters": "Wohnquartiere", "Living Area": "Wohnquartiere", "Canteen": "Kantine", "Meeting Tower": "Versammlungsturm",
    "Leadworks": "Bleiwerk", "Mining and Smelting": "Bergbau und Schmelze", "Furnace Controls": "Hochofensteuerung",
    "Lead Mould": "Bleiform", "Tunnels and Ducts": "Tunnel und Schächte", "Tunnels and Ducts 1": "Tunnel und Schächte 1",
    "Tunnels and Ducts 2": "Tunnel und Schächte 2", "Tunnels": "Tunnel", "Tunnels.": "Tunnel",
    "Canyons and Catacombs": "Schluchten und Katakomben", "Secrets": "Geheimnisse", "Drop Lifts": "Fallaufzüge",
    "Droplifts": "Fallaufzüge", "Egg Chambers": "Eierkammern", "Inorganics 1": "Anorganisches 1", "Inorganics 2": "Anorganisches 2",
    "Pilot's Chamber": "Pilotenkammer", "Pilots chambers 1": "Pilotenkammer 1", "Pilots chambers 2": "Pilotenkammer 2",
    "Pilots chambers 3": "Pilotenkammer 3", "Pilots chambers 4": "Pilotenkammer 4", "Pilots chambers 5": "Pilotenkammer 5",
    "Inorganics": "Anorganisches", "Drop lifts": "Fallaufzüge", "Egg chambers": "Eierkammern",
    "Canyons and catacombs": "Schluchten und Katakomben", "Lead mould": "Bleiform", "Furnace controls": "Hochofensteuerung",
    "Tunnels and ducts 1": "Tunnel und Schächte 1", "Tunnels and ducts 2": "Tunnel und Schächte 2", "Meeting tower": "Versammlungsturm",
    "Living quarters": "Wohnquartiere", "Atmosphere basement": "Atmosphären-Untergeschoss", "Security catwalks": "Sicherheitsstege",
    "Atmosphere processor": "Atmosphärenprozessor", "Ammunition dump 3": "Munitionslager 3", "Ammunition dump 2": "Munitionslager 2",
    "Ammunition dump": "Munitionslager", "Med. lab": "Medizinlabor", "Recreation rooms": "Freizeiträume", "Outer complex": "Außenkomplex",
}
ARENAS = {"Colony Hive": "Kolonie-Nest", "Foundry Lair": "Gießerei-Nest", "Derelict Lair": "Wrack-Nest"}
DIFFICULTIES = {"Acid Reign": "Säureherrschaft", "Raging Terror": "Rasender Terror", "Xenomania": "Xenomanie"}

UI = {
    # main menu
    "Continue": "Fortsetzen", "Continue from mission": "Fortsetzen ab Mission", "with your saved equipment.": "mit gespeicherter Ausrüstung.",
    "Return to your current game.": "Zurück zum laufenden Spiel.", "Resume Game": "Spiel fortsetzen", "Start": "Starten",
    "Choose a difficulty and begin the solo campaign.": "Schwierigkeitsgrad wählen und die Einzelspieler-Kampagne beginnen.",
    "Extermination": "Ausrottung",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "Jage Xenomorphe mit einem Trupp Alien-Bändiger in drei Kolonie-Missionen.",
    "Survival": "Überleben", "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "Wehre Angriffswellen im klassischen Überleben ab oder stelle dich fünf Königinnen in „Rache der Königin!“.",
    "Custom Maps": "Eigene Karten", "Custom map support is planned for a future update.": "Eigene Karten sind für ein späteres Update geplant.",
    "Online Co-Op": "Online-Koop", "Online Co-op": "Online-Koop",
    "Host or join the full campaign or either Survival mode with a friend.": "Spiele die Kampagne oder einen Überlebensmodus mit einem Freund – als Host oder Gast.",
    "Load": "Laden", "Choose an end-of-mission save and restore your equipment and progress.": "Wähle einen Spielstand vom Missionsende und lade Ausrüstung und Fortschritt.",
    "Options": "Optionen", "Adjust graphics, display, audio, and controls.": "Grafik, Anzeige, Ton und Steuerung einstellen.",
    "Enter Password": "Passwort eingeben", "Enter an original level password or cheat code.": "Ein Level-Passwort des Originals oder einen Cheat-Code eingeben.",
    "Stats": "Statistik", "Review campaign progress, Survival records, and achievements.": "Kampagnenfortschritt, Überlebensrekorde und Erfolge ansehen.",
    "Replays": "Wiederholungen", "Watch recorded gameplay and open its screenshots.": "Aufgezeichnete Spiele ansehen und ihre Screenshots öffnen.",
    "Exit": "Beenden", "Close Alien Trilogy and return to Windows.": "Alien Trilogy beenden und zu Windows zurückkehren.",
    "F1: Options": "F1: Optionen", "Arrow keys: select/change   Enter: confirm   Esc: back": "Pfeiltasten: wählen/ändern   Enter: bestätigen   Esc: zurück",
    # stats
    "Victory": "Sieg", "Campaign missions cleared": "Abgeschlossene Missionen", "Perfect": "Perfekt", "Survival runs": "Überlebensrunden",
    "Wins": "Siege", "Survival kills": "Abschüsse (Überleben)", "Deaths": "Tode", "Ammo used": "Verbrauchte Munition", "Minutes played": "Gespielte Minuten",
    "Best score": "Höchste Punktzahl", "Best waves": "Meiste Wellen", "Achievements": "Erfolge", "Points": "Punkte", "Saved replays": "Gespeicherte Wiederholungen",
    # extermination
    "Continue Extermination - Level": "Ausrottung fortsetzen - Level", "3: Queen's Lair": "3: Nest der Königin", "Play Extermination": "Ausrottung spielen",
    "Load Extermination": "Ausrottung laden", "Back": "Zurück", "Continue Extermination": "Ausrottung fortsetzen",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "Säubere drei Kolonie-Decks, sichere die Erkennungsmarken der Crew und besiege die Königin.",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "Weiter ab dem erreichten Ausrottungs-Level (eigener Spielstand, getrennt von Story und Koop).",
    "Play the Extermination level saved in this slot.": "Das in diesem Platz gespeicherte Ausrottungs-Level spielen.",
    "Save this Extermination level to this slot (you restart it from its beginning).": "Dieses Ausrottungs-Level hier speichern (es beginnt dann von vorn).",
    "Save this Extermination level to one of Extermination's own slots.": "Dieses Level in einem Ausrottungs-Speicherplatz sichern.",
    "Load a level from Extermination's own save slots.": "Ein Level aus den Ausrottungs-Speicherplätzen laden.",
    "Play an Extermination level from one of its three save slots.": "Ein Ausrottungs-Level aus einem der drei Speicherplätze spielen.",
    "Extermination level": "Ausrottungs-Level", "saved to slot": "gespeichert in Platz",
    # replays and stats pages
    "Watch Replay": "Wiederholung ansehen", "Screenshots": "Screenshots", "Older Replay": "Ältere Wiederholung", "Newer Replay": "Neuere Wiederholung",
    "Unlocked Achievements": "Freigeschaltete Erfolge", "All Achievements": "Alle Erfolge", "Survival Run History": "Überlebens-Verlauf",
    "Previous achievement": "Vorheriger Erfolg", "Next achievement": "Nächster Erfolg", "No recorded gameplay yet.": "Noch keine Aufzeichnungen.",
    "No achievements unlocked yet.": "Noch keine Erfolge freigeschaltet.", "points": "Punkte", "Unlocked": "Freigeschaltet", "Locked": "Gesperrt",
    "/101 unlocked": "/101 freigeschaltet", "No Survival runs recorded.": "Noch keine Überlebensrunden.", "Run History": "Verlauf",
    "Previous run": "Vorherige Runde", "Next run": "Nächste Runde", "Main menu": "Hauptmenü",
    "Play the selected recorded mission or Survival run.": "Die gewählte Aufzeichnung abspielen.", "Open the screenshot folder for this replay.": "Den Screenshot-Ordner dieser Wiederholung öffnen.",
    "Select an older recording.": "Eine ältere Aufzeichnung wählen.", "Select a more recent recording.": "Eine neuere Aufzeichnung wählen.",
    "Browse the achievements you have earned.": "Deine Erfolge ansehen.", "Browse the full achievement list and its requirements.": "Alle Erfolge und ihre Bedingungen ansehen.",
    "Review kills, accuracy, waves, and score for each recorded run.": "Abschüsse, Treffsicherheit, Wellen und Punkte jeder Runde ansehen.",
    "View the previous achievement in this list.": "Vorheriger Erfolg der Liste.", "View the next achievement in this list.": "Nächster Erfolg der Liste.",
    "View an older Survival run.": "Eine ältere Überlebensrunde ansehen.", "View a more recent Survival run.": "Eine neuere Überlebensrunde ansehen.",
    "No screenshots for this replay yet.": "Zu dieser Wiederholung gibt es noch keine Screenshots.", "Could not open the screenshots folder.": "Der Screenshot-Ordner ließ sich nicht öffnen.",
    "Replay data could not be played.": "Die Wiederholung ließ sich nicht abspielen.", "Replay recording stopped": "Aufzeichnung gestoppt",
    # survival menu
    "Arena": "Arena", "Xeno Skulls": "Xeno-Schädel", "Play Classic Survival": "Klassisches Überleben", "Play Queen's Revenge!": "Rache der Königin!",
    "Scoring Skulls": "Punkte-Schädel", "Fun Skulls": "Spaß-Schädel", "ON": "AN", "OFF": "AUS", "No score": "Keine Wertung",
    "Survive ten waves and defeat the final Queen in the selected arena.": "Überlebe zehn Wellen und besiege die letzte Königin in der gewählten Arena.",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "Wähle zwischen Kolonie-Nest, Gießerei-Nest und Wrack-Nest.",
    "Start with all five weapons and defeat five Queens in one wave.": "Starte mit allen fünf Waffen und besiege fünf Königinnen in einer Welle.",
    "Choose modifiers for your next Survival run.": "Modifikatoren für die nächste Überlebensrunde wählen.",
    "Increase the challenge for a higher final score.": "Mehr Herausforderung für eine höhere Endwertung.",
    "Change the rules for fun and disable scoring for the run.": "Regeln zum Spaß ändern – die Runde wird nicht gewertet.",
    "Enabling any Fun Skull makes the run unscored.": "Mit einem Spaß-Schädel wird die Runde nicht gewertet.",
    "Arena map unavailable": "Arenakarte nicht verfügbar", "White: start\nAmber: elevators": "Weiß: Start\nGelb: Aufzüge",
    "Missing arena files for": "Arenadateien fehlen für", "Classic Survival": "Klassisches Überleben", "Queen's Revenge!": "Rache der Königin!",
    "Campaign": "Kampagne",
    # co-op
    "Host game": "Spiel hosten", "Host IP": "Host-IP", "Paste invitation code": "Einladungscode einfügen", "Invitation code: pasted": "Einladungscode: eingefügt",
    "Join game": "Beitreten", "Difficulty": "Schwierigkeit", "TCP port": "TCP-Port", "Mode": "Modus", "Mode: Campaign": "Modus: Kampagne",
    "Mode: Classic Survival": "Modus: Klassisches Überleben", "Mode: Queen's Revenge!": "Modus: Rache der Königin!", "Start session": "Sitzung starten",
    "Copy invitation code": "Einladungscode kopieren", "Leave lobby": "Lobby verlassen", "Ready - waiting": "Bereit - warte", "Ready": "Bereit",
    "Scores": "Punkte", "Exit to main menu": "Zum Hauptmenü", "Return to co-op lobby": "Zurück zur Lobby", "Disconnect": "Trennen", "TEAM SCORE": "TEAMPUNKTE",
    "Open a lobby using the selected mode and arena.": "Eine Lobby mit gewähltem Modus und Arena öffnen.", "Choose the campaign or a Survival mode.": "Kampagne oder Überlebensmodus wählen.",
    "Enter the host's IP address before joining.": "Vor dem Beitreten die IP-Adresse des Hosts eingeben.",
    "Connect using the host's address, TCP port, and invitation code.": "Mit Adresse, TCP-Port und Einladungscode des Hosts verbinden.",
    "Set the connection port. Both players must use the same port.": "Verbindungsport festlegen. Beide Spieler brauchen denselben Port.",
    "Start the selected mode once your teammate is ready.": "Den gewählten Modus starten, sobald dein Mitspieler bereit ist.",
    "Copy the session invitation to share with your teammate.": "Die Einladung für deinen Mitspieler kopieren.",
    "Close your connection and return to the main menu.": "Verbindung trennen und zum Hauptmenü zurückkehren.",
    "You are ready. The host can start the campaign.": "Du bist bereit. Der Host kann starten.", "Tell the host you are ready to play.": "Dem Host mitteilen, dass du bereit bist.",
    "View the team's points, kills, and deaths.": "Punkte, Abschüsse und Tode des Teams ansehen.",
    "Return to the lobby with your teammate after the campaign.": "Nach der Kampagne mit dem Mitspieler zur Lobby zurück.",
    "Leave the co-op session and return to the main menu.": "Die Koop-Sitzung verlassen und zum Hauptmenü zurückkehren.",
    "The host advances after a pass or retries a failed mission.": "Der Host macht nach einem Erfolg weiter oder wiederholt eine gescheiterte Mission.",
    "Paste the invitation code shared by the host.": "Den Einladungscode des Hosts einfügen.", "Set the difficulty for the next hosted campaign.": "Schwierigkeit der nächsten gehosteten Kampagne.",
    "Type the host IPv4 address. Enter to finish.": "IPv4-Adresse des Hosts eingeben. Enter zum Beenden.", "Type TCP port (1-65535). Enter to finish.": "TCP-Port (1-65535) eingeben. Enter zum Beenden.",
    "Unavailable during co-op": "Im Koop nicht verfügbar", "Cheats unavailable in co-op": "Cheats im Koop nicht verfügbar",
    "Cheats are disabled during online co-op.": "Im Online-Koop sind Cheats deaktiviert.",
    # pause menu and weapons
    "9mm Pistol": "9-mm-Pistole", "Shotgun": "Schrotflinte", "Flamethrower": "Flammenwerfer", "Pulse Rifle": "Pulsgewehr", "Smart Gun": "Smartgun",
    "Smartgun": "Smartgun", "Pulse rifle": "Pulsgewehr", "Pistol": "Pistole", "9mm automatic": "9-mm-Automatik", "Batteries": "Batterien",
    "Mission": "Mission", "Save Game": "Speichern", "Load Game": "Laden", "Exit Game": "Spiel beenden", "Selected": "Ausgewählt", "Available": "Verfügbar",
    "Not available": "Nicht verfügbar", "Ammunition": "Munition", "Clips": "Magazine",
    "Inspect this weapon and equip it if you own it.": "Waffe ansehen und ausrüsten, falls vorhanden.",
    "Check available batteries and use one on a nearby compatible panel.": "Batterien prüfen und eine an einem passenden Panel in der Nähe einsetzen.",
    "Review mission objectives and the map if you have the Auto Mapper.": "Missionsziele ansehen – und die Karte, falls du den Auto-Mapper hast.",
    "End the current session and return to the title screen.": "Spiel beenden und zum Titelbildschirm zurückkehren.", "Return to the title screen.": "Zurück zum Titelbildschirm.",
    "Open the confirmation to quit Alien Trilogy.": "Alien Trilogy beenden.", "batteries available": "Batterien verfügbar", "Weapon not available": "Waffe nicht verfügbar",
    "You have not collected this weapon.": "Du hast diese Waffe noch nicht.",
    # results
    "Retry Mission": "Mission wiederholen", "Quit Game": "Spiel beenden", "Continue game": "Weiterspielen", "Save game": "Speichern",
    "MISSION ASSESSMENT": "MISSIONSBEWERTUNG", "Aliens": "Aliens", "ENTER PASSWORD": "PASSWORT EINGEBEN", "LEVEL PASSWORD": "LEVEL-PASSWORT",
    "MISSION COMPLETE": "MISSION ERFÜLLT", "MISSION FAILED": "MISSION GESCHEITERT", "Required": "Benötigt",
    "Continue to the mission result options.": "Weiter zu den Optionen nach der Mission.", "Reveal the full mission statistics.": "Die gesamte Missionsstatistik zeigen.",
    "Restart the failed mission from its entrance.": "Die gescheiterte Mission von vorn beginnen.", "Proceed to the next mission.": "Weiter zur nächsten Mission.",
    "Choose a slot for your mission progress and equipment.": "Einen Speicherplatz für Fortschritt und Ausrüstung wählen.",
    "Progress and carried loot saved.": "Fortschritt und Ausrüstung gespeichert.", "Enter": "Bestätigen",
    "Submit the entered level password or cheat code.": "Das eingegebene Passwort bzw. den Cheat-Code bestätigen.",
    "CHEATS ACTIVATED": "CHEATS AKTIVIERT", "INVALID PASSWORD": "UNGÜLTIGES PASSWORT",
    "Progress not saved": "Fortschritt nicht gespeichert", "Continue without saving": "Ohne Speichern weiter",
    "Your progress is not saved. Quitting before your next save loses this mission.": "Dein Fortschritt ist nicht gespeichert. Wenn du vor dem nächsten Speichern aufhörst, ist diese Mission verloren.",
    # cheats
    "Player indestructible: On": "Unverwundbar: An", "Player indestructible: Off": "Unverwundbar: Aus", "Unlimited ammunition: On": "Unbegrenzte Munition: An",
    "Unlimited ammunition: Off": "Unbegrenzte Munition: Aus", "Gimme weapons": "Alle Waffen", "Starting level": "Start-Level", "Player indestructible": "Unverwundbar",
    "Toggle protection from damage.": "Schutz vor Schaden ein- oder ausschalten.", "Unlimited ammunition": "Unbegrenzte Munition",
    "Toggle unlimited ammunition.": "Unbegrenzte Munition ein- oder ausschalten.", "Grant all weapons.": "Alle Waffen erhalten.",
    "Choose which mission a new campaign starts on.": "Mit welcher Mission eine neue Kampagne beginnt.", "Manage the cheats unlocked by password.": "Per Passwort freigeschaltete Cheats verwalten.",
    # options
    "SFX and music": "Effekte und Musik", "Controls": "Steuerung", "Camera Sway": "Kamerawackeln", "Graphics": "Grafik", "Credits": "Mitwirkende",
    "Language": "Sprache", "Cheats": "Cheats", "Volume": "Lautstärke", "Difficulty (Locked)": "Schwierigkeit (gesperrt)", "Camera Sway: On": "Kamerawackeln: An",
    "Camera Sway: Off": "Kamerawackeln: Aus", "Choose the language the game is shown in. Language packs go in the languages folder.": "Die Sprache des Spiels wählen. Sprachpakete gehören in den Ordner „languages“.",
    "Adjust sound effects, music, and headphone audio.": "Soundeffekte, Musik und Kopfhörerklang einstellen.", "Set keyboard, mouse, and controller inputs.": "Tastatur, Maus und Controller belegen.",
    "Choose the default difficulty for a new campaign.": "Schwierigkeit für eine neue Kampagne wählen.", "Toggle camera and weapon movement while walking or running.": "Kamera- und Waffenbewegung beim Gehen und Laufen ein- oder ausschalten.",
    "Set the display mode, rendering quality, and frame rate.": "Anzeigemodus, Bildqualität und Bildrate einstellen.",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Die Mitwirkenden von Alien Trilogy: Remastered und des Originals.",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "Blättern: erst Alien Trilogy: Remastered, dann das Original.",
    "Return to the main menu.": "Zurück zum Hauptmenü.", "Return to the previous menu.": "Zurück zum vorigen Menü.",
    "Difficulty stays locked for the current campaign.": "In der laufenden Kampagne bleibt die Schwierigkeit fest.", "Difficulty is locked for this campaign.": "Die Schwierigkeit dieser Kampagne ist gesperrt.",
    "selected for the next mission": "für die nächste Mission gewählt", "Select the easiest campaign difficulty.": "Den leichtesten Schwierigkeitsgrad wählen.",
    "Select the standard campaign difficulty.": "Den normalen Schwierigkeitsgrad wählen.", "Select the hardest campaign difficulty.": "Den schwersten Schwierigkeitsgrad wählen.",
    "Save anywhere: On": "Überall speichern: An", "Save anywhere: Off": "Überall speichern: Aus", "Save anywhere": "Überall speichern",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "In der Kampagne jederzeit über das Pausemenü speichern und laden (F5 speichert, F8 lädt). „Aus“ behält das Speichern des Originals.",
    "Save State": "Zustand speichern", "Load State": "Zustand laden", "Save the game exactly as it is now.": "Das Spiel genau so speichern, wie es gerade ist.",
    "Return to a moment you saved.": "Zu einem gespeicherten Moment zurückkehren.", "Save the game exactly as it is now to this slot.": "Das Spiel genau so in diesem Platz speichern.",
    "Return to the moment saved in this slot.": "Zum Moment in diesem Platz zurückkehren.", "Save anywhere is off (Options)": "Überall speichern ist aus (Optionen)",
    "Save states are for the solo campaign only": "Zustände speichern geht nur in der Einzelspieler-Kampagne", "Cannot save now": "Speichern gerade nicht möglich",
    "Cannot save while dead": "Tot kann nicht gespeichert werden", "Cannot save with a facehugger attached": "Mit einem Facehugger im Gesicht kann nicht gespeichert werden",
    "This slot has no save state": "Dieser Platz ist leer", "This save state is from another version of the game": "Dieser Spielstand stammt von einer anderen Version",
    "This save state is damaged": "Dieser Spielstand ist beschädigt", "This file is not a save state": "Diese Datei ist kein Spielstand",
    "The saved mission is not installed": "Die gespeicherte Mission ist nicht vorhanden", "This save state is from a different map": "Dieser Spielstand gehört zu einer anderen Karte",
    # controls
    "Fire": "Feuern", "Grenade / secondary fire": "Granate / Zweitfeuer", "Use": "Benutzen", "Next weapon": "Nächste Waffe", "Previous weapon": "Vorherige Waffe",
    "Sprint": "Sprinten", "Objectives": "Ziele", "Auto mapper": "Auto-Mapper", "Auto Mapper": "Auto-Mapper", "Pause": "Pause", "Forward": "Vorwärts",
    "Backward": "Rückwärts", "Strafe left": "Seitwärts links", "Strafe right": "Seitwärts rechts", "Restart": "Neustart", "Left mouse": "Linke Maustaste",
    "Right mouse": "Rechte Maustaste", "Middle mouse": "Mittlere Maustaste", "Mouse sensitivity": "Mausempfindlichkeit", "Invert mouse: On": "Maus invertieren: An",
    "Invert mouse: Off": "Maus invertieren: Aus", "Invert mouse": "Maus invertieren", "Restore defaults": "Standard wiederherstellen", "Controller settings": "Controller-Einstellungen",
    "Choose a new keyboard or mouse input for this action.": "Eine neue Taste oder Maustaste für diese Aktion wählen.",
    "Press a key or mouse button. Esc cancels.": "Taste oder Maustaste drücken. Esc bricht ab.",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "Wie schnell sich die Kamera mit der Maus dreht. Unter 1.0 für Mäuse mit hoher DPI.", "Reverse vertical mouse look.": "Vertikale Mausrichtung umkehren.",
    "Reset the controls to their default settings.": "Steuerung auf Standard zurücksetzen.", "Adjust controller aim, vibration, and button bindings.": "Zielen, Vibration und Tastenbelegung des Controllers einstellen.",
    # controller
    "Controller: On": "Controller: An", "Controller: Off": "Controller: Aus", "Horizontal sensitivity": "Horizontale Empfindlichkeit", "Vertical sensitivity": "Vertikale Empfindlichkeit",
    "Invert look: On": "Blick invertieren: An", "Invert look: Off": "Blick invertieren: Aus", "Stick deadzone": "Stick-Totzone", "Vibration": "Vibration",
    "Vibration: Off": "Vibration: Aus", "Remap buttons": "Tasten belegen", "Test vibration": "Vibration testen", "Restore controller defaults": "Controller-Standard wiederherstellen",
    "Restore default layout": "Standardbelegung wiederherstellen", "No controller connected": "Kein Controller verbunden", "Controller": "Controller",
    "Enable or disable controller input.": "Controller-Eingabe ein- oder ausschalten.", "Adjust how fast the right stick turns the camera.": "Wie schnell der rechte Stick die Kamera dreht.",
    "Adjust how fast the right stick looks up and down.": "Wie schnell der rechte Stick nach oben und unten blickt.", "Invert look": "Blick invertieren",
    "Reverse vertical camera movement on the right stick.": "Vertikale Bewegung des rechten Sticks umkehren.", "Set how far a stick must move before it responds.": "Wie weit ein Stick bewegt werden muss, bevor er reagiert.",
    "Adjust controller rumble strength.": "Stärke der Vibration einstellen.", "Choose a controller input for each action.": "Für jede Aktion eine Controller-Taste wählen.",
    "Play a short rumble on the connected controller.": "Kurze Vibration am verbundenen Controller.", "Reset controller settings and bindings.": "Controller-Einstellungen und Belegung zurücksetzen.",
    "Reset controller bindings to the default layout.": "Tastenbelegung auf Standard zurücksetzen.", "Assign a different controller input to this action.": "Dieser Aktion eine andere Taste zuweisen.",
    "Shows the currently detected controller.": "Der erkannte Controller.", "Testing vibration": "Vibration wird getestet", "Vibration is off": "Vibration ist aus",
    "Press a button/trigger.": "Taste oder Trigger drücken.", "or Esc cancels.": "oder Esc bricht ab.", "Default layout restored": "Standardbelegung wiederhergestellt",
    "Navigate": "Navigieren", "Choose": "Wählen", "Assign": "Zuweisen", "Button assigned": "Taste zugewiesen", "Select": "Auswahl", "Confirm": "Bestätigen",
    "Use / select": "Benutzen / wählen", "Resume": "Weiter", "Controller disconnected": "Controller getrennt",
    "Vibration is unavailable on this controller connection": "Bei dieser Verbindung ist keine Vibration möglich",
    "Hit vibration: Off": "Treffer-Vibration: Aus", "Hit vibration: Light": "Treffer-Vibration: Leicht", "Hit vibration: Strong": "Treffer-Vibration: Stark", "Hit vibration": "Treffer-Vibration",
    "Rumble when you are hurt: Strong folgt dem Schaden": "",
    "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.": "Vibration bei Treffern: „Stark“ richtet sich nach dem Schaden, „Leicht“ ist ein kurzer, fester Impuls.",
    "Left stick": "Linker Stick", "Right stick": "Rechter Stick", "D-pad up": "Steuerkreuz oben", "D-pad down": "Steuerkreuz unten", "D-pad left": "Steuerkreuz links", "D-pad right": "Steuerkreuz rechts",
    # volume
    "Sound Effects": "Soundeffekte", "Disc Music": "CD-Musik", "Spatial audio: Headphones": "Raumklang: Kopfhörer", "Spatial audio: Stereo": "Raumklang: Stereo",
    "Spatial audio": "Raumklang", "Adjust the volume of effects, weapons, and menu sounds.": "Lautstärke von Effekten, Waffen und Menütönen.",
    "Adjust the volume of the original soundtrack.": "Lautstärke des Original-Soundtracks.", "Switch between headphone spatial audio and stereo.": "Zwischen Kopfhörer-Raumklang und Stereo wechseln.",
    "Audio device could not start": "Das Audiogerät konnte nicht starten",
    # graphics
    "Display: Windowed": "Anzeige: Fenster", "Display: Borderless fullscreen": "Anzeige: Randloses Vollbild", "Display: Fullscreen": "Anzeige: Vollbild",
    "Resolution": "Auflösung", "Rendering: Full resolution": "Darstellung: Volle Auflösung", "Rendering: Performance": "Darstellung: Leistung", "Graphics API": "Grafik-API",
    "Software": "Software", "Field of view": "Sichtfeld", "degrees": "Grad", "Aspect ratio": "Seitenverhältnis", "Frame rate": "Bildrate",
    "Frame rate: Unlimited": "Bildrate: Unbegrenzt", "Vertical sync: On": "VSync: An", "Vertical sync: Off": "VSync: Aus",
    "Antialiasing: Off (GPU only)": "Kantenglättung: Aus (nur GPU)", "Antialiasing": "Kantenglättung", "Antialiasing: Off": "Kantenglättung: Aus",
    "Monitor": "Monitor", "Primary display": "Hauptbildschirm", "Texture filtering: Nearest (software)": "Texturfilter: Keiner (Software)",
    "Texture filtering: Bilinear": "Texturfilter: Bilinear", "Texture filtering: Nearest (original)": "Texturfilter: Keiner (Original)",
    "Performance display: On (F10)": "Leistungsanzeige: An (F10)", "Performance display: Off (F10)": "Leistungsanzeige: Aus (F10)",
    "Crosshair: Off": "Fadenkreuz: Aus", "Crosshair: Static": "Fadenkreuz: Statisch", "Crosshair: Reactive": "Fadenkreuz: Dynamisch", "Crosshair": "Fadenkreuz",
    "HD textures: On": "HD-Texturen: An", "HD textures: Off": "HD-Texturen: Aus", "HD textures": "HD-Texturen", "HD Texture Pack": "HD-Texturpaket",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "Nutzt ElectronicRaves HD-Texturpaket im Ordner „textures“. Braucht einen GPU-Renderer. „Aus“ behält die Originaltexturen.",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "HD-Texturen brauchen DirectX 11, DirectX 12 oder Vulkan",
    "Free look: On": "Freie Sicht: An", "Free look: Off": "Freie Sicht: Aus", "Free look": "Freie Sicht", "Look (hold)": "Umsehen (halten)",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "Mit Maus oder rechtem Stick nach oben und unten sehen. „Aus“ ist das Original: „Umsehen“ halten und Vorwärts/Rückwärts benutzen.",
    "CRT filter: Off": "CRT-Filter: Aus",
    "CRT filter: Game": "CRT-Filter: Spiel",
    "CRT filter: Map": "CRT-Filter: Karte",
    "CRT filter: Both": "CRT-Filter: Beides",
    "CRT filter": "CRT-Filter",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "Scanlines und die weichen Ränder einer Bildröhre über dem Spiel, der Karte oder beidem, wie ein alter Fernseher.",
    "Draw distance: Original": "Sichtweite: Original",
    "Draw distance: Far": "Sichtweite: Weit",
    "Draw distance: Farther": "Sichtweite: Weiter",
    "Draw distance: Farthest": "Sichtweite: Am weitesten",
    "Draw distance": "Sichtweite",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "Wie weit die Level beleuchtet bleiben, bevor sie ins Schwarze übergehen. „Original“ ist die kurze Blende des Originalspiels.",
    "Always run: On": "Immer rennen: An",
    "Always run: Off": "Immer rennen: Aus",
    "Always run": "Immer rennen",
    "Run without holding Sprint. Holding Sprint then walks instead.": "Rennen, ohne „Sprinten“ zu halten. Gehaltenes „Sprinten“ lässt dann gehen.",
    "Enemy flinching: Original": "Gegner zucken: Original",
    "Enemy flinching: Reduced": "Gegner zucken: Reduziert",
    "Enemy flinching": "Gegner zucken",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "„Reduziert“: Gegner zucken nur bei jedem vierten Treffer statt bei jedem, Dauerfeuer kann sie nicht mehr lähmen. Der Schaden bleibt gleich.",
    "Mouse 4": "Maustaste 4",
    "Mouse 5": "Maustaste 5",
    "Wheel up": "Mausrad hoch",
    "Wheel down": "Mausrad runter",
    "Restart Mission": "Mission neu starten",
    "Start this mission again from its entrance, with the equipment you brought into it.": "Diese Mission von vorn beginnen, mit der Ausrüstung, die du mitgebracht hast.",
    "Scroll the briefing with Up/Down or the mouse wheel.": "Das Briefing mit Hoch/Runter oder dem Mausrad scrollen.",
    "Record replays: On": "Replays aufzeichnen: An",
    "Record replays: Off": "Replays aufzeichnen: Aus",
    "Record replays": "Replays aufzeichnen",
    "Delete Replay": "Replay löschen",
    "Delete All Replays": "Alle Replays löschen",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "Jede Mission und jede Survival-Runde aufzeichnen, um sie auf dieser Seite anzusehen. „Aus“ spart Speicherplatz.",
    "Delete this replay for good. Its screenshots are kept.": "Dieses Replay endgültig löschen. Seine Screenshots bleiben erhalten.",
    "Keep this replay.": "Dieses Replay behalten.",
    "Delete every replay for good. Screenshots are kept.": "Alle Replays endgültig löschen. Screenshots bleiben erhalten.",
    "Keep your replays.": "Deine Replays behalten.",
    "Replay deleted": "Replay gelöscht",
    "All replays deleted": "Alle Replays gelöscht",
    "The replay could not be deleted": "Das Replay konnte nicht gelöscht werden",
    "Weapon switch: Original": "Waffenwechsel: Original",
    "Weapon switch: Fast": "Waffenwechsel: Schnell",
    "Weapon switch": "Waffenwechsel",
    "Level fades: On": "Levelblenden: An",
    "Level fades: Off": "Levelblenden: Aus",
    "Level fades": "Levelblenden",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "„Original“ senkt die Waffe aus dem Bild und hebt die nächste, wie im Original. „Schnell“ wechselt sofort.",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "Zu Levelbeginn einblenden und sich am Ausgang im Aufzug umdrehen, während ausgeblendet wird. „Aus“ lädt sofort.",
    "Brightness": "Helligkeit", "# (original)": "# (Original)",
    "Contrast": "Kontrast",
    "Gamma": "Gamma",
    "Highlights": "Lichter",
    "Midtones": "Mitteltöne",
    "Shadows": "Schatten",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "Verstärkt oder mildert den Unterschied zwischen Dunkel und Hell. 0 ist das Original.",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "Hebt oder senkt die Mitte des Bereichs, ohne Schwarz und Weiß zu verändern. 0 ist das Original.",
    "Brighten or dim the lightest parts. 0 is the original.": "Hellt die hellsten Bereiche auf oder dämpft sie. 0 ist das Original.",
    "Brighten or dim the middle shades. 0 is the original.": "Hellt die Mitteltöne auf oder dämpft sie. 0 ist das Original.",
    "Lift or deepen the darkest parts. 0 is the original.": "Hebt oder vertieft die dunkelsten Bereiche. 0 ist das Original.",
    "Keep these settings and return to Graphics.": "Diese Einstellungen behalten und zu Grafik zurückkehren.",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "Helligkeit, Kontrast, Gamma, Lichter, Mitteltöne und Schatten, mit dem Spiel live im Hintergrund, während du sie änderst.",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "Macht die Level heller oder dunkler. 5 ist das Original; die Anzeige bleibt gleich.",
    "Reload": "Nachladen",
    "Damage flash: On": "Trefferblitz: An", "Damage flash: Off": "Trefferblitz: Aus", "Damage flash": "Trefferblitz",
    "Flash the edges of the screen red when you are hurt. Off keeps the original look.": "Bei Treffern leuchten die Bildränder rot auf. „Aus“ behält den Look des Originals.",
    "Display": "Anzeige", "Switch between windowed, borderless fullscreen, and fullscreen.": "Zwischen Fenster, randlosem Vollbild und Vollbild wechseln.",
    "Choose the game's display resolution.": "Die Auflösung des Spiels wählen.", "Rendering": "Darstellung",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "Volle Auflösung oder sparsamere Darstellung im Leistungsmodus.",
    "Choose a renderer. Restart the game to apply the change.": "Renderer wählen. Wirkt nach einem Neustart.",
    "Adjust how much of the world is visible. HUD size stays the same.": "Wie viel von der Welt sichtbar ist. Die HUD-Größe bleibt gleich.",
    "Choose the shape of the gameplay area.": "Form des Spielbereichs wählen.", "Set a maximum frame rate or allow unlimited FPS.": "Höchste Bildrate festlegen oder unbegrenzt erlauben.",
    "Vertical sync": "VSync", "Sync presentation to the monitor to reduce tearing.": "Ausgabe mit dem Monitor synchronisieren, gegen Bildrisse.",
    "Smooth geometry edges with MSAA on a GPU renderer.": "Kanten mit MSAA glätten (GPU-Renderer).", "Choose which monitor displays the game.": "Monitor für das Spiel wählen.",
    "Texture filtering": "Texturfilter", "Choose sharp original pixels or smoother bilinear textures.": "Scharfe Original-Pixel oder weichere bilineare Texturen.",
    "Performance display": "Leistungsanzeige", "Show or hide FPS and frame time. You can also press F10.": "FPS und Frametime ein- oder ausblenden. Auch mit F10.",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "Dynamisch: ein Fadenkreuz je Waffe, das sich beim Schießen und Laufen öffnet und auf einem Ziel rot wird.",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "Bilinearer Filter braucht DirectX 11, DirectX 12 oder Vulkan",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "MSAA braucht DirectX 11, DirectX 12 oder Vulkan",
    "Restart the game to apply the graphics API.": "Starte das Spiel neu, um die Grafik-API zu wechseln.",
    "Display mode unavailable. Using borderless fullscreen.": "Anzeigemodus nicht verfügbar. Randloses Vollbild wird verwendet.", "Auto": "Auto",
    # slots and confirmations
    "No": "Nein", "Yes": "Ja", "Slot": "Platz", "- Empty": "- Leer", "- Level": "- Level", "Empty": "Leer", "This slot is empty.": "Dieser Platz ist leer.",
    "No valid progress save is available.": "Kein gültiger Spielstand vorhanden.", "Could not save to this slot.": "Speichern in diesem Platz fehlgeschlagen.",
    "Load campaign progress and equipment from this slot.": "Fortschritt und Ausrüstung aus diesem Platz laden.",
    "Save the next mission and your carried equipment to this slot.": "Nächste Mission und Ausrüstung in diesem Platz speichern.",
    "Replace the current mission and choose a difficulty for a new campaign.": "Laufendes Spiel ersetzen und Schwierigkeit für eine neue Kampagne wählen.",
    "Keep your current campaign.": "Die laufende Kampagne behalten.", "Restart this mission from its entrance.": "Diese Mission von vorn beginnen.",
    "Keep playing from your current position.": "Von der aktuellen Position weiterspielen.", "Close the game. Progress since your last save will be lost.": "Spiel beenden. Fortschritt seit dem letzten Speichern geht verloren.",
    "Cancel and return to the previous screen.": "Abbrechen und zurück.", "Close the map and return to the game.": "Karte schließen und zurück ins Spiel.",
    # objectives
    "Eggs": "Eier", "Facehuggers": "Facehugger", "Chestbursters": "Chestburster", "Bambi aliens": "Bambi-Aliens", "Warriors": "Krieger", "Queen": "Königin",
    "Ceiling aliens": "Decken-Aliens", "Colonists": "Kolonisten", "Guards": "Wachen", "Soldiers": "Soldaten", "Synthetics": "Synthetiker", "Handlers": "Bändiger",
    "Explosive barrels": "Sprengfässer", "Crates": "Kisten", "Reinforced barricades": "Verstärkte Barrikaden", "Control panels": "Schalttafeln",
    "Doors unlocked": "Türen entriegelt", "Lifts activated": "Aufzüge aktiviert", "ID tags": "Erkennungsmarken", "Objective type": "Zieltyp",
    "Complete the mission objectives and reach the extraction point.": "Erfülle die Missionsziele und erreiche den Abholpunkt.",
    "Mission objectives incomplete — press B": "Missionsziele unerfüllt – B drücken", "Extraction complete": "Abholung abgeschlossen",
    # pickups and messages
    "Seismic charges": "Seismische Sprengladungen", "Battery": "Batterie", "Night vision goggles": "Nachtsichtgerät", "9mm ammunition clip": "9-mm-Magazin",
    "Shotgun cartridges": "Schrotpatronen", "Pulse rifle clip": "Pulsgewehr-Magazin", "Grenades": "Granaten", "Flamethrower fuel": "Treibstoff für den Flammenwerfer",
    "Flamethower fuel": "Treibstoff für den Flammenwerfer", "Smartgun ammunition": "Smartgun-Munition", "Identity tag": "Erkennungsmarke", "Hypo pack": "Hypo-Pack",
    "Hypo Pack": "Hypo-Pack", "Acid vest": "Säureweste", "Body suit": "Schutzanzug", "Medikit": "Medikit", "MediKit": "Medikit", "DermPatch": "Hautpflaster",
    "Boots": "Stiefel", "Protective boots": "Schutzstiefel", "Adrenaline": "Adrenalin", "Adreneline burst": "Adrenalinschub", "Shoulder lamp": "Schulterlampe",
    "Shoulder Lamp": "Schulterlampe", "Night Vision": "Nachtsicht", "Item": "Gegenstand", "none": "keiner",
    "Steam valve closed": "Dampfventil geschlossen", "Flame jet shut down": "Flammendüse abgeschaltet", "Invalid level action": "Ungültige Aktion",
    "Power or another switch is required": "Strom oder ein anderer Schalter nötig", "Battery required": "Batterie benötigt", "Panel already activated": "Panel schon aktiviert",
    "Lift requires another switch": "Aufzug braucht einen anderen Schalter", "This level mechanism is not integrated yet": "Dieser Mechanismus funktioniert noch nicht",
    "No action linked to this panel": "Dieses Panel steuert nichts", "Panel activated": "Panel aktiviert", "Panel inactive": "Panel inaktiv",
    "Door activated": "Tür geöffnet", "Door powered up": "Tür mit Strom versorgt", "Door locked": "Tür verriegelt", "Lift activated": "Aufzug aktiviert",
    "Activate the linked power or battery panel": "Aktiviere das verbundene Strom- oder Batteriepanel",
    "Shoulder lamp recharged.": "Schulterlampe aufgeladen.", "No shoulder lamp collected.": "Keine Schulterlampe vorhanden.",
    "Auto Mapper not collected in this level": "Auto-Mapper in diesem Level nicht gefunden", "No ammo available": "Keine Munition", "rounds available": "Schuss",
    "No pulse rifle grenades": "Keine Pulsgewehr-Granaten", "No seismic charges": "Keine seismischen Sprengladungen", "Lethal surface": "Tödlicher Boden",
    "Molten surface damage": "Schaden durch Schmelze", "Corrosive surface damage": "Schaden durch Säure", "Restarted": "Neu gestartet",
    "Resumed gameplay": "Spiel fortgesetzt", "Achievement unlocked": "Erfolg freigeschaltet", "ALARM": "ALARM", "Enter: mission assessment": "Enter: Missionsbewertung",
    "Mission brief": "Einsatzbefehl", "Incoming data transfer ...": "Datenübertragung ...", "Reveal briefing": "Einsatzbefehl zeigen",
    "Hit Enter to Continue...": "Enter drücken zum Fortfahren...", "Loading data": "Daten werden geladen", "Game Over": "Game Over",
    "Health": "Gesundheit", "Armor": "Panzerung", "RELOADING": "NACHLADEN", "Live enemies": "Lebende Gegner",
    # survival
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "ZWEI KÖNIGINNEN TOT - NACHSCHUB ABGEWORFEN", "THE QUEEN DESCENDS FROM HER THRONE.": "DIE KÖNIGIN STEIGT VON IHREM THRON.",
    "THE QUEEN IS AGITATED.": "DIE KÖNIGIN IST UNRUHIG.", "THE QUEEN IS LIVID.": "DIE KÖNIGIN IST WÜTEND.", "THE QUEEN IS NOT PLEASED.": "DIE KÖNIGIN IST NICHT ERFREUT.",
    "Overrun": "Überrannt", "Could not save Survival run history.": "Der Überlebens-Verlauf ließ sich nicht speichern.", "LAST LIFE": "LETZTES LEBEN",
    "QUEEN'S REVENGE!": "RACHE DER KÖNIGIN!", "LEVEL CLEARED": "LEVEL GESÄUBERT", "ALL FIVE QUEENS DEFEATED": "ALLE FÜNF KÖNIGINNEN BESIEGT",
    "EVERY WAVE SURVIVED": "ALLE WELLEN ÜBERLEBT", "THE QUEEN IS DEAD": "DIE KÖNIGIN IST TOT", "(UNSCORED)": "(OHNE WERTUNG)", "Score": "Punkte",
    "Kills": "Abschüsse", "Time": "Zeit", "Accuracy": "Treffsicherheit",
    # extermination
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "Sind die Eierkammern gesäubert – jedes Alien, jede Marke –, bringt der Ausgangsaufzug den Trupp hinab ins Nest der Königin. Dort wartet eine Smartgun. Töte die Königin.",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "NEST DER KÖNIGIN - SMARTGUN NEHMEN UND LOSLEGEN", "CREW ARCHIVES": "CREW-ARCHIV",
    "QUARANTINE LOCKERS": "QUARANTÄNE-SPINDE", "RELAY CONTROL": "RELAIS-STEUERUNG", "COOLANT MONITORING": "KÜHLMITTEL-ÜBERWACHUNG", "DEPARTURE LOUNGE": "ABFLUGHALLE",
    "SHUTTLE SECURITY": "SHUTTLE-SICHERHEIT", "RECOVER ALL ID TAGS FIRST": "ERST ALLE MARKEN SICHERN", "CLEAR THE DECK FIRST": "ERST DAS DECK SÄUBERN",
    "DEFEAT THE QUEEN BEFORE BOARDING": "VOR DEM EINSTEIGEN DIE KÖNIGIN BESIEGEN", "CREW ID TAG RECOVERED": "CREW-MARKE GESICHERT",
    "RECOVER THIS AREA'S ID TAGS FIRST": "ERST DIE MARKEN DIESES BEREICHS SICHERN", "CLEAR THIS AREA FIRST": "ERST DIESEN BEREICH SÄUBERN",
    "REVIVING HANDLER": "BÄNDIGER WIRD WIEDERBELEBT", "HANDLER": "BÄNDIGER", "IS BACK ON THEIR FEET": "IST WIEDER AUF DEN BEINEN", "- ACCESS GRANTED": "- ZUGANG GEWÄHRT",
    "ACCESS GRANTED": "ZUGANG GEWÄHRT", "THE QUEEN IS DEAD - EXTRACTION INBOUND": "DIE KÖNIGIN IST TOT - ABHOLUNG KOMMT",
    "EXTERMINATION COMPLETE - SHUTTLE AWAY": "AUSROTTUNG ABGESCHLOSSEN - SHUTTLE STARTET", "KILL THE QUEEN": "TÖTE DIE KÖNIGIN",
    "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "NIMM DIE SMARTGUN - DANN TÖTE DIE KÖNIGIN",
    "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "DECK GESÄUBERT - ZUM AUFZUG INS NEST DER KÖNIGIN",
    "DECK CLEAR - TO THE EXIT ELEVATOR": "DECK GESÄUBERT - ZUM AUSGANGSAUFZUG", "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "MARKEN DES BEREICHS GESICHERT - ZUM AUFZUG",
    "(THIS AREA)": "(DIESER BEREICH)", "FACE THE ELEVATOR WALL, USE: BACK TO": "ZUR AUFZUGWAND DREHEN, BENUTZEN: ZURÜCK NACH", "USE: OPEN": "BENUTZEN: ÖFFNEN",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "MARKE DARIN: KISTE AUFSCHIESSEN", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "MARKE DARIN: SPIND AUFSCHIESSEN",
    "USE: SEARCH BOX": "BENUTZEN: KISTE DURCHSUCHEN", "USE: SEARCH LOCKER": "BENUTZEN: SPIND DURCHSUCHEN", "USE: TAKE TAG": "BENUTZEN: MARKE NEHMEN",
    "DOWN - HOLD USE TO REVIVE": "AM BODEN - BENUTZEN HALTEN ZUM WIEDERBELEBEN", "DEFEAT THE QUEEN": "BESIEGE DIE KÖNIGIN",
    # photo mode and replays
    "Photo mode": "Fotomodus", "PHOTO MODE - Press H to hide guides, Enter to capture": "FOTOMODUS - H blendet Hilfen aus, Enter macht ein Foto",
    "Photo saved": "Foto gespeichert", "Could not save screenshot": "Screenshot konnte nicht gespeichert werden",
    "- Paused (click to capture mouse)": "- Pausiert (klicken, um die Maus zu fangen)",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "WIEDERHOLUNG PAUSIERT   Leertaste: weiter   P: Fotomodus   Esc: Ende",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "WIEDERHOLUNG   Leertaste: Pause   P: Fotomodus   Esc: Ende",
    "Roll": "Neigung", "Speed": "Tempo", "Filter": "Filter", "Torch": "Lampe", "Grid": "Raster", "Off": "Aus", "Thirds": "Drittel",
    "Depth of field": "Schärfentiefe", "Depth of field: Off": "Schärfentiefe: Aus", "Focus: centre of frame": "Fokus: Bildmitte", "Capture": "Foto",
    "Camera Speed": "Kameratempo", "Grid: Off": "Raster: Aus", "Grid: Rule of Thirds": "Raster: Drittelregel", "Grid: Crosshair & Frame": "Raster: Kreuz und Rahmen",
    "Studio Fill Light: ON": "Fülllicht: AN", "Studio Fill Light: OFF": "Fülllicht: AUS", "Camera Roll Reset": "Kameraneigung zurückgesetzt",
    "Reset roll": "Neigung zurücksetzen", "Normal": "Normal", "Noir (B&W)": "Noir (S/W)", "Motion Tracker (Phosphor)": "Bewegungsmelder (Phosphor)",
    "Surveillance (CCTV)": "Überwachung (CCTV)", "Hive Amber": "Nest-Bernstein", "Sepia": "Sepia", "Predator Tint": "Predator-Farbton", "Noir": "Noir",
    "Phosphor": "Phosphor", "CCTV": "CCTV", "Sticks Fly / Look": "Sticks: Fliegen / Blick", "Down / Up": "Runter / Hoch",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD Fliegen   Leertaste/C Hoch/Runter   Z/X Neigung   R Zurücksetzen   [ ] Zoom",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F Filter   G Raster   L Lampe   . Schritt   , / Schärfentiefe   Alt Maus-Regler",
    "H Hide UI   Enter Capture   Esc Exit": "H Ausblenden   Enter Foto   Esc Ende",
    # skulls
    "Acid Skull": "Säure-Schädel", "Crippled Skull": "Lahm-Schädel", "Broken Visor Skull": "Kaputtes-Visier-Schädel", "Gun Malfunction Skull": "Ladehemmung-Schädel",
    "Exoskeleton Upgrade Skull": "Exoskelett-Schädel", "Trigger Finger Skull": "Abzugsfinger-Schädel", "Electric Boots Skull": "Elektrostiefel-Schädel",
    "Infinite Ammo Skull": "Endlosmunition-Schädel", "Honey, I Shrunk The Kids Skull": "„Liebling, ich habe die Kinder geschrumpft“-Schädel",
    "Rocket Man Skull": "Raketenmann-Schädel", "Last Stand Skull": "Letztes-Gefecht-Schädel", "No Resupply Skull": "Kein-Nachschub-Schädel",
    "Swarm Skull": "Schwarm-Schädel", "Chain Reaction Skull": "Kettenreaktion-Schädel", "Facehugger Party Skull": "Facehugger-Party-Schädel",
    "Lucky Dip Skull": "Wundertüte-Schädel", "Game Over, Man! Skull": "„Game Over, Mann!“-Schädel",
    "Enemy acid deals twice the damage.": "Feindliche Säure macht doppelten Schaden.", "Walk and sprint 25% slower.": "Gehen und Sprinten 25 % langsamer.",
    "Hides the gameplay HUD.": "Blendet das HUD aus.", "Firing uses twice the normal ammo.": "Schießen verbraucht doppelt so viel Munition.",
    "Xenos, the Queen, synths and humans have 25% more health.": "Xenos, Königin, Synthetiker und Menschen haben 25 % mehr Gesundheit.",
    "Fire twice as fast.": "Doppelt so schnell feuern.", "Walk and sprint twice as fast.": "Doppelt so schnell gehen und sprinten.",
    "Infinite ammo, charges and grenades.": "Endlos Munition, Ladungen und Granaten.",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "Manche Gegner wirken halb oder doppelt so groß. Die Trefferzonen bleiben gleich.",
    "Every gun fires grenades using its own ammo.": "Jede Waffe verschießt Granaten mit ihrer eigenen Munition.", "You have one life for the entire run.": "Ein Leben für die ganze Runde.",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "Feste Depots sind anfangs voll und füllen sich nie nach. Gegner lassen weiter Beute fallen.",
    "25% more Xenos per wave. The active enemy limit stays the same.": "25 % mehr Xenos pro Welle. Die Höchstzahl gleichzeitiger Gegner bleibt.",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "Fässer und Granaten-Abschüsse lösen mit 50 % eine zweite Explosion aus.",
    "Some Xenos are replaced by facehuggers each wave.": "In jeder Welle werden einige Xenos durch Facehugger ersetzt.",
    "Each wave equips a random weapon you own and gives you ammo for it.": "Jede Welle rüstet eine zufällige deiner Waffen aus und gibt dir Munition dafür.",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "Gegner machen doppelten Schaden. Mit Exoskelett-Schädel 20-fache Punkte.",
    # achievements
    "Hicks would approve...": "Hicks wäre zufrieden...", "Relight my Fire...": "Entfache mein Feuer...", "10x24mm caseless action.": "10x24 mm, hülsenlos.",
    "Time for Payback!": "Zeit für Rache!", "This thing is crap!": "Das Ding ist Schrott!", "Eat that!": "Friss das!", "Let it burn!": "Lass es brennen!",
    "Colonial Marines' finest!": "Die Besten der Colonial Marines!", "There's nothing left of 'em!": "Von denen ist nichts übrig!", "Nothing can phase me!": "Mich haut nichts um!",
    "Tough as old boots!": "Zäh wie Leder!", "I'll never get that time back...": "Diese Zeit krieg ich nie zurück...", "Red... or white gloop mist": "Roter... oder weißer Schleimnebel",
    "Green mush everywhere!": "Überall grüner Brei!", "Well done you.": "Gut gemacht.", "Hold the line!": "Haltet die Stellung!", "Hive cleaned out.": "Nest ausgeräumt.",
    "Into the furnace.": "Ab in den Ofen.", "Forged in acid.": "In Säure geschmiedet.", "Nobody home...": "Niemand zu Hause...", "Scrap the lot of 'em!": "Alles verschrotten!",
    "Not a scratch.": "Kein Kratzer.", "Tour of duty.": "Dienstzeit.", "Skull and bones.": "Schädel und Knochen.", "Last Marine standing.": "Der letzte Marine.",
    "Better together.": "Gemeinsam besser.", "Bug stomper.": "Käferzertreter.",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "Finde die Schrotflinte in Abschnitt 1, Level 1: Eingang",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "Finde den Flammenwerfer in Abschnitt 1, Level 2: Außenkomplex",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "Finde das Pulsgewehr in Abschnitt 1, Level 4: Medizinlabor",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "Finde die Smartgun in Abschnitt 2, Level 4: Bleiwerk",
    "Kill 50 enemies with the Pistol (resets upon death)": "Töte 50 Gegner mit der Pistole (beim Tod zurückgesetzt)",
    "Kill 100 enemies with the Shotgun (resets upon death)": "Töte 100 Gegner mit der Schrotflinte (beim Tod zurückgesetzt)",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "Töte 75 Gegner mit dem Flammenwerfer (beim Tod zurückgesetzt)",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "Töte 200 Gegner mit dem Pulsgewehr (beim Tod zurückgesetzt)",
    "Kill 150 enemies with the Smartgun (resets upon death)": "Töte 150 Gegner mit der Smartgun (beim Tod zurückgesetzt)",
    "Reach 400 health or more": "Erreiche 400 Gesundheit oder mehr", "Reach 200 armour": "Erreiche 200 Panzerung",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "Töte 10 Xenomorph-Krieger mit der Pistole (beim Tod zurückgesetzt)",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "Töte 15 Soldaten, Synthetiker oder Bändiger der Firma mit der Schrotflinte (beim Tod zurückgesetzt)",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "Töte 30 Facehugger oder Chestburster mit der Smartgun (beim Tod zurückgesetzt)",
    "Finish off an Alien Queen using the Pistol": "Erledige eine Alien-Königin mit der Pistole",
    "Survive 5 waves in the Colony Hive": "Überlebe 5 Wellen im Kolonie-Nest", "Win the Colony Hive: all 10 waves and the Queen": "Gewinne im Kolonie-Nest: alle 10 Wellen und die Königin",
    "Survive 5 waves in the Foundry Lair": "Überlebe 5 Wellen im Gießerei-Nest", "Win the Foundry Lair: all 10 waves and the Queen": "Gewinne im Gießerei-Nest: alle 10 Wellen und die Königin",
    "Survive 5 waves in the Derelict Lair": "Überlebe 5 Wellen im Wrack-Nest", "Win the Derelict Lair: all 10 waves and the Queen": "Gewinne im Wrack-Nest: alle 10 Wellen und die Königin",
    "Win a Survival arena without losing a life": "Gewinne eine Arena, ohne ein Leben zu verlieren", "Win all three Survival arenas": "Gewinne alle drei Arenen",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "Gewinne eine Arena mit mindestens 3 Punkte-Schädeln",
    "Win a Survival arena with the Last Stand Skull on": "Gewinne eine Arena mit dem Letztes-Gefecht-Schädel",
    "Win a Survival arena in online co-op (not yet available)": "Gewinne eine Arena im Online-Koop (noch nicht verfügbar)",
    "Kill 250 enemies in one Survival run": "Töte 250 Gegner in einer Überlebensrunde",
    # the original program's text
    "Start game": "Spiel starten", "Load game": "Spiel laden", "Display credits": "Mitwirkende", "Camera sway": "Kamerawackeln", "Enter password": "Passwort eingeben",
    "Controller options": "Controller-Optionen", "Music volume": "Musiklautstärke", "Sound effects volume": "Effektlautstärke", "Video Mode": "Videomodus",
    "Secrets:": "Geheimnisse:", "Mission:": "Mission:", "Aliens:": "Aliens:", "Game Saved": "Spiel gespeichert", "SELECT CONTROL METHOD": "STEUERUNG WÄHLEN",
    "EXIT GAME": "SPIEL BEENDEN", "CDDA VOLUME": "MUSIKLAUTSTÄRKE", "SFX VOLUME": "EFFEKTLAUTSTÄRKE", "ARE YOU SURE ?": "BIST DU SICHER?", "* Loading data *": "* Daten werden geladen *",
    "Music": "Musik", "SFX": "Effekte", "Quit": "Beenden", "Accept": "Annehmen", "Delete": "Löschen", "NO": "NEIN", "YES": "JA", "None": "Keine",
}
UI.pop("Rumble when you are hurt: Strong folgt dem Schaden", None)
COUNTED = {
    "NEXT WAVE IN #": "NÄCHSTE WELLE IN #", "WAVE #/#": "WELLE #/#", "ENEMIES #": "GEGNER #", "LIVES #": "LEBEN #", "SCORE #": "PUNKTE #",
    "# WAVES, # LIVES": "# WELLEN, # LEBEN", "# LIVES LEFT": "NOCH # LEBEN", "XENOS LEFT #": "XENOS ÜBRIG: #", "CREW ID TAGS # / #": "CREW-MARKEN # / #",
    "Section # Level #": "Abschnitt # Level #", "Section # - Level #": "Abschnitt # - Level #", "Section # Supply Drop #": "Abschnitt #, Nachschub #",
    "# batteries available": "# Batterien verfügbar", "Batteries #": "Batterien #", "Kills #": "Abschüsse #", "# Available": "# verfügbar", "Ammunition #": "Munition #",
    "Ammunition #   Clips #": "Munition #   Magazine #", "#/# unlocked": "#/# freigeschaltet", "# points": "# Punkte", "Mission: #%": "Mission: #%",
    "Required: #%": "Benötigt: #%", "Track #": "Titel #", "Wave #": "Welle #", "# degrees": "# Grad", "Slot #": "Platz #", "Slot # - Empty": "Platz # - Leer",
    "Slot # - Level #": "Platz # - Level #", "Extermination level # saved to slot #": "Ausrottungs-Level # in Platz # gespeichert",
    "State saved to slot #": "Zustand in Platz # gespeichert", "State loaded from slot #": "Zustand aus Platz # geladen",
}
TITLES = {
    "OPTIONS": "OPTIONEN", "GRAPHICS": "GRAFIK", "VOLUME": "LAUTSTÄRKE", "CONTROLS": "STEUERUNG", "CONTROLLER": "CONTROLLER",
    "CONTROLLER-BINDINGS": "TASTENBELEGUNG", "DIFFICULTY": "SCHWIERIGKEIT", "NEW-DIFFICULTY": "SCHWIERIGKEIT", "SURVIVAL": "ÜBERLEBEN", "COOP": "KOOP",
    "COOP-LOBBY": "LOBBY", "COOP-PAUSE": "PAUSE", "COOP-SCORES": "PUNKTE", "COOP-RESULTS": "ERGEBNIS", "STATS": "STATISTIK", "ACHIEVEMENTS": "ERFOLGE",
    "UNLOCKED ACHIEVEMENTS": "FREIGESCHALTETE ERFOLGE", "REPLAYS": "WIEDERHOLUNGEN", "COLONY ISOLATION": "AUSROTTUNG", "EXTERMINATION LOAD": "AUSROTTUNG LADEN",
    "EXTERMINATION SAVE": "AUSROTTUNG SPEICHERN", "LOAD": "LADEN", "SAVE": "SPEICHERN", "PASSWORD": "PASSWORT", "CONFIRM": "BEENDEN",
    "NEW-CONFIRM": "NEUES SPIEL", "RESTART-CONFIRM": "NEU STARTEN?", "CHEATS": "CHEATS", "CREDITS": "MITWIRKENDE", "MISSION": "MISSION", "MAP": "KARTE",
    "SURVIVAL RESULTS": "ÜBERLEBEN - ERGEBNIS", "SURVIVAL-HISTORY": "ÜBERLEBENS-VERLAUF", "STATE SAVE": "ZUSTAND SPEICHERN", "STATE LOAD": "ZUSTAND LADEN",
    "PROGRESS NOT SAVED": "NICHT GESPEICHERT",
}

DUMP = """&0Hier kannst du dein Arsenal auffüllen,
&0aber wir können nur &160 Sekunden&0
&0schweben: Der Bereich zerstört sich
&0gleich selbst.
#
&0Rüste dich aus, bevor wir dich
&0herausholen."""
TUNNELS = """&0Wir konnten die Ventilatoren kurz
&0anhalten. Geh hinein und rüste dich
&0aus dem Lager der Häftlinge auf.
#
&0Wir schätzen, du hast &160 Sekunden&0."""
INORGANICS = """&0Im Knochenschiff wurde weiteres
&0anorganisches Material entdeckt.
&0Auch hier vermuten wir Munition.
#
&0Du hast &145 Sekunden&0, um hinein-
&0zugehen und dich einzudecken, bevor
&0wir dich aus dem gefährlichen
&0Bereich holen."""
BRIEFINGS = {
    "1.1.1": ("Eingang", """&0Räume den Eingang für das Landungs-
&0team der Marines: Beseitige die
&0Barrikaden aus Kisten und Fässern
&0und erledige alle &1Xenomorphe&0, die
&0dir begegnen.
#
&0Die &1Fässer&0 sind für den Transport
&0geschützt, deine 9 mm richtet gegen
&0sie nichts aus. Such dir andere
&0Mittel."""),
    "1.1.2": ("Außenkomplex", """&0Finde den Hauptverteilerraum und
&0aktiviere alle drei Schalttafeln.
&0So kommst du tiefer in die Kolonie.
#
&0Sammle alle &1seismischen Spreng-
&1ladungen&0 ein: Ohne sie lassen sich
&1provisorische Wände&0 nicht sprengen."""),
    "1.1.3": ("Munitionslager 1", DUMP), "1.1.4": ("Munitionslager 2", DUMP), "1.1.5": ("Munitionslager 3", DUMP),
    "1.2.2": ("Freizeiträume", """&0Die Rückeroberung der Kolonie läuft
&0gut. Doch wie befürchtet ist unser
&1Sicherheitspersonal&0 infiziert und
&0muss ausgeschaltet werden.
#
&0Schalte &1alle Lichter&0 ein, vernichte
&0alles Lebende und zieh dich zurück,
&0damit wir die Leichen entfernen und
&0den Bereich wieder besiedeln können."""),
    "1.3.1": ("Medizinlabor", """&0Wieder ist ein Teil der Kolonie
&0völlig verseucht.
#
&0Beseitige alle &1feindlichen Lebens-
&1formen&0, damit die Marines den
&0Bereich sichern und verdächtige
&0Proben zur Vernichtung bergen.
#
&0Sammle alle &1Erkennungsmarken&0, damit
&0wir sicher sind, dass keine Probe
&0heimlich entfernt wurde."""),
    "1.4.1": ("Garage", """&0Vor der großen Infektion wollten
&0einige Kolonisten Proben aus Profit-
&0gier herausschmuggeln - angeblich im
&0Auftrag der Firma.
#
&0Über die Garage liefen alle Kisten
&0in die Kolonie und hinaus.
&1Zerstöre alle Kisten samt Inhalt&0,
&0damit dieser Schmuggel aufhört."""),
    "1.5.4": ("Atmosphären-Unterebene", """&0Dieser Abschnitt ist ein idealer
&0Kokon-Speicher für die Xenomorphe
&0und der äußere Rand dessen, was wir
&0für das Nest der Königin halten.
#
&0Einst wurden &1Synthetiker&0 zum Schutz
&0der Kolonisten abgesetzt, doch alle
&0Kolonisten sind &1infiziert&0. Die
&1Synthetiker&0 bewachen noch immer den
&0Weg. Schalte sie aus."""),
    "1.5.5": ("Sicherheitsstege", """&0Hier kannst du dein Arsenal auf-
&0füllen. Die Hitze des Prozessors ist
&0enorm und könnte die Triebwerke
&0abwürgen. Wir können nur &130 Sekunden&0
&0schweben."""),
    "1.6.1": ("Atmosphären-Untergeschoss", """&0Spüre alle übrigen Kolonisten auf
&0und sichere ihre &1Erkennungsmarken&0,
&0damit wir Tempo und Ausmaß der
&0Infektion einschätzen können.
#
&0Wir glauben, dass diese &1Kolonisten&0
&0noch leben. Durchsuche den Bereich
&0gründlich nach Nestern, in denen sie
&0festgehalten werden könnten."""),
    "1.6.2": ("Nest der Königin", """&0Du hast offenbar die &1Königin&0
&0gefunden. Vernichte sie, damit wir
&0jede Spur von Leben entfernen und
&0die Kolonie neu besiedeln können.
#
&0Viel Glück."""),
    "2.1.1": ("Wohnquartiere", """&0Das Gefängnis ist an einen &1neuen&0
&0Xenomorph-Stamm gefallen.
#
&0Vernichte alles Lebende und &1suche
&1die Waffenverstecke&0 der früheren
&0Häftlinge. Lass dich von nichts
&0aufhalten."""),
    "2.1.2": ("Kantine", """&0Dies ist ein Hochsicherheitstrakt.
#
&0Alle Häftlinge sind verschwunden.
&0Ihre &1Erkennungsmarken&0 liegen im
&0ganzen Abschnitt verstreut.
#
&1Sammle&0 alle &1Marken&0, damit wir die
&0Fähigkeiten des neuen Stammes
&0genau beurteilen können."""),
    "2.1.3": ("Versammlungsturm", """&0Wir brauchen Zugang zum &1zentralen
&1Versammlungsturm&0. Wegen Alter und
&0Bauweise der Anlagen liegen viele
&0Schalttafeln für die Plattformen weit
&0weg von ihren Mechanismen.
#
&1Senke alle Aufzüge&0 und &1öffne alle
&1Türen&0, damit der ganze Turmkomplex
&0frei zugänglich ist."""),
    "2.2.2": ("Bleiwerk", """&0Dieser Abschnitt wurde lange nicht
&0gewartet. Viele &1Gasleitungen unter
&1Druck&0 sind verfallen und machen
&0das Betreten sehr gefährlich.
#
&0Finde die Schalttafeln für die
&1Flammendüsen&0 und &1stoppe den
&1Gasfluss&0."""),
    "2.4.2": ("Tunnel und Schächte", TUNNELS), "2.4.3": ("Tunnel und Schächte", TUNNELS),
    "2.3.1": ("Bergbau und Schmelze", """&0Wieder deuten unsere Informationen
&0auf einen illegalen Plan hin, Proben
&0aus Profitgier zur Erde zu schaffen.
&0Das widersprach völlig der Religion
&0des Gefängnisses.
#
&1Zerstöre alle Kisten&0, die Proben
&0enthalten könnten, und jedes Wesen,
&0das dir im Weg steht."""),
    "2.3.2": ("Hochofensteuerung", """&0Hitze und Druck haben Dampfrohre
&0bersten lassen, der Bereich ist
&0hochgefährlich.
#
&0Geh hinein, finde die Schalttafeln
&0für den &1Dampf&0 und &1stell ihn ab&0,
&0damit ein nachrückendes Team sicher
&0hineinkommt."""),
    "2.6.2": ("Bleiform", """&0Du wirst in einem Bereich abgesetzt,
&0in dem ein &1Hunde-Stamm&0 der Xeno-
&0morphe haust. Er ist hochgefährlich
&0und hat bisher jeden Versuch ver-
&0eitelt, den Bereich zu sichern.
#
&0Geh hinein und &1öffne alle Bereiche&0,
&0indem du in der Hauptkammer &1alle
&1Türen über die Schalttafeln&0 öffnest."""),
    "2.6.3": ("Nest der Königin", """&0Die Königin ist gefunden. Sie muss
&0sterben, wenn wir das Gefängnis für
&0andere Häftlinge wieder aufbauen
&0wollen.
#
&1Vernichte sie&0 und &1ihre Brut&0, damit
&0wir aufräumen und jede Spur dieses
&0Dings beseitigen können."""),
    "3.1.1": ("Tunnel", """&0Wir glauben, die erste Infektion
&0kam aus diesem verlassenen
&1Knochenschiff&0. Wir müssen es
&0erkunden, um den Ursprung der
&0Xenomorphe auf diesem Planeten
&0zu finden.
#
&0Nutze die biomechanischen &1Aufzüge&0
&0und bahne den Weg zur Pilotenkammer,
&0damit wir die Kadaver bergen können."""),
    "3.2.1": ("Pilotenkammer", """&0Von hier aus ist das ganze Knochen-
&0schiff erreichbar. Finde die
&1aktive Luftschleuse&0, um tiefer
&0vorzudringen.
#
&0Sichere von diesem Zentrum aus jeden
&0Abschnitt, damit unsere Landetrupps
&0frei hineinkönnen."""),
    "3.3.1": ("Schluchten und Katakomben", """&0Bei einem früheren Versuch, diesen
&0Teil des Schiffs zu halten, sind
&1Hunde-Stämme&0 der Xenomorphe
&0ausgebrochen.
#
&0Suche nach Verstecken, in denen sie
&0hausen könnten, und &1vernichte diese
&1Xenomorphe&0."""),
    "3.2.2": ("Pilotenkammer", """&0Gut gemacht. Du bist zurück im
&0Zentrum des Schiffs und hast &1eine
&1weitere Luftschleuse&0 geöffnet.
#
&0Keine Zeit verlieren. Weitere Bereiche
&0warten, und die Zeit drängt."""),
    "3.5.1": ("Geheimnisse", """&0Der letzte Landetrupp wurde gefangen
&0und infiziert. Finde diese Männer
&0und töte sie, damit sie keine
&0weiteren ihrer Art hervorbringen.
#
&0Sammle ihre &1Erkennungsmarken&0 als
&0Beweis, dass jeder &1ausgeschaltet&0
&0wurde."""),
    "3.5.2": ("Anorganisches 1", """&0Nahe einem Bereich voller erwach-
&0sener Xenomorphe wurde anorganisches
&0Material entdeckt. Wir vermuten
&0Munition.
#
&0Du hast &145 Sekunden&0, um hinein-
&0zugehen und dich einzudecken, bevor
&0wir dich herausholen."""),
    "3.2.3": ("Pilotenkammer", """&0Du betrittst wieder die &1Haupt-
&1kammer&0 des Schiffs. Dein Einsatz hat
&0einen weiteren Abschnitt geöffnet.
#
&0Leider hast du dabei einige
&1Xenomorphe&0 hereingelassen. Besser,
&0du &1erledigst sie&0, bevor du
&0weitergehst."""),
    "3.7.1": ("Fallaufzüge", """&0Hier wurden &1Synthetiker&0 aufgestellt,
&0um &1Schmuggler&0 von Proben &1abzu-
&1schrecken&0. Entfernen können wir sie
&0nicht mehr. Sie töten auf Sicht.
#
&0Nach Prüfung der Daten kann die
&0Firma den Verlust dieser... Mit-
&0arbeiter verkraften. &1Schalte sie
&1aus&0, damit der Bereich frei wird."""),
    "3.5.3": ("Anorganisches 2", INORGANICS),
    "3.2.4": ("Pilotenkammer", """&0Du betrittst wieder die Hauptkammer
&0des Schiffs. Dein Einsatz hat einen
&0weiteren Abschnitt geöffnet. Nach
&0der Zahl der Krieger zu urteilen,
&0bist du sehr tief im Knochenschiff."""),
    "3.8.1": ("Eierkammern", """&0Wir glauben, du bist &1nahe&0 an der
&1zentralen&0 Brutstätte - genug Eier,
&0um jede große Kolonie zu infizieren.
#
&1Zerstöre&0 alle &1Eier&0 - für die
&0Zukunft aller, die diesen öden Ort
&0einmal betreten."""),
    "3.2.5": ("Pilotenkammer", """&0Du näherst dich den letzten Ab-
&0schnitten des &1Knochenschiffs&0. Vor-
&0sicht: Unseren Infos nach baut
&0eine &1Königin&0 ein Nest.
#
&1Säubere die Hauptkammer&0 von allen
&0Gefahren, damit wir den toten
&0Piloten untersuchen können."""),
    "3.9.1": ("Nest der Königin", """&0Die letzte Aufgabe steht bevor.
#
&0Es endet, wo es einst begann.
#
&0Du &1musst&0 siegen.
#"""),
}


def main():
    entries = dict(UI)
    for english, german in {**LEVELS, **ARENAS, **DIFFICULTIES}.items():
        entries.setdefault(english, german)
    levels = [("1", "1", "Entrance"), ("1", "2", "Outer Complex"), ("1", "3", "Recreation Rooms"), ("1", "4", "Medical Lab"),
              ("1", "5", "Garage"), ("1", "6", "Atmosphere Processor"), ("1", "7", "Atmosphere Basement"), ("1", "8", "Queen's Lair 1"),
              ("2", "1", "Living Quarters"), ("2", "2", "Canteen"), ("2", "3", "Meeting Tower"), ("2", "4", "Leadworks"),
              ("2", "5", "Mining and Smelting"), ("2", "6", "Furnace Controls"), ("2", "7", "Lead Mould"), ("2", "8", "Queen's Lair 2"),
              ("3", "1", "Tunnels"), ("3", "2", "Canyons and Catacombs"), ("3", "3", "Secrets"), ("3", "4", "Drop Lifts"),
              ("3", "5", "Egg Chambers"), ("3", "6", "Queen's Lair 3")]
    for section, level, name in levels:
        de = LEVELS[name]
        entries[f"Complete Section {section} Level {level}: {name}"] = f"Schließe Abschnitt {section}, Level {level} ab: {de}"
        entries[f"Complete Section {section} Level {level} ({name}) with 100% kills, secrets and objectives"] = \
            f"Schließe Abschnitt {section}, Level {level} ({de}) mit 100 % Abschüssen, Geheimnissen und Zielen ab"
        for difficulty, de_difficulty in DIFFICULTIES.items():
            entries[f"Complete Section {section} Level {level} ({name}) on {difficulty} difficulty"] = \
                f"Schließe Abschnitt {section}, Level {level} ({de}) auf „{de_difficulty}“ ab"
    drops = [("1", "1", "Ammunition Dump"), ("1", "2", "Ammunition Dump 2"), ("1", "3", "Ammunition Dump 3"), ("1", "4", "Security Catwalks"),
             ("2", "1", "Tunnels and Ducts 1"), ("2", "2", "Tunnels and Ducts 2"), ("3", "1", "Inorganics 1"), ("3", "2", "Inorganics 2")]
    for section, drop, name in drops:
        entries[f"Find and complete Section {section} Supply Drop {drop}: {name}"] = \
            f"Finde und schließe Abschnitt {section}, Nachschub {drop} ab: {LEVELS[name]}"
    entries.update(TITLES)
    entries.update(COUNTED)
    lines = ["// Alien Trilogy: Remastered - German language pack (written for this game; tools/build_german_pack.py).",
             "// Corrections welcome: edit this file, or the tables in tools/build_german_pack.py.",
             "@name Deutsch", "@code de", ""]
    for english, german in entries.items():
        if german:
            lines += [english.replace("\n", "\\n"), "= " + german.replace("\n", "\\n"), ""]
    for code, (title, body) in BRIEFINGS.items():
        lines += [f"@mission {code}", f"@title {title}"] + body.split("\n") + ["@end", ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"{OUT}: {len(entries)} lines, {len(BRIEFINGS)} briefings")


if __name__ == "__main__":
    main()

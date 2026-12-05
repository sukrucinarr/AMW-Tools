"""Write languages/it.txt, the Italian language pack (see tools/pack_builder.py).

Usage: python tools/build_italian_pack.py
"""
from pack_builder import write_pack

LEVELS = {
    "Entrance": "Ingresso", "Outer Complex": "Complesso esterno", "Recreation Rooms": "Sale ricreative", "Medical Lab": "Laboratorio medico",
    "Garage": "Garage", "Atmosphere Processor": "Processore atmosferico", "Atmosphere Basement": "Seminterrato atmosferico",
    "Atmosphere Sub-level": "Sottolivello atmosferico", "Queen's Lair": "Tana della Regina", "Queen's Lair 1": "Tana della Regina 1",
    "Queen's Lair 2": "Tana della Regina 2", "Queen's Lair 3": "Tana della Regina 3", "Ammunition Dump": "Deposito munizioni",
    "Ammunition Dump 2": "Deposito munizioni 2", "Ammunition Dump 3": "Deposito munizioni 3", "Security Catwalks": "Passerelle di sicurezza",
    "Living Quarters": "Alloggi", "Canteen": "Mensa", "Meeting Tower": "Torre delle riunioni", "Leadworks": "Fonderia di piombo",
    "Mining and Smelting": "Miniera e fusione", "Furnace Controls": "Controllo fornaci", "Lead Mould": "Stampo di piombo",
    "Tunnels and Ducts": "Tunnel e condotti", "Tunnels and Ducts 1": "Tunnel e condotti 1", "Tunnels and Ducts 2": "Tunnel e condotti 2",
    "Tunnels": "Tunnel", "Canyons and Catacombs": "Canyon e catacombe", "Secrets": "Segreti", "Drop Lifts": "Montacarichi",
    "Egg Chambers": "Camere delle uova", "Inorganics 1": "Inorganici 1", "Inorganics 2": "Inorganici 2", "Pilot's Chamber": "Camera del pilota",
}
ARENAS = {"Colony Hive": "Alveare della colonia", "Foundry Lair": "Tana della fonderia", "Derelict Lair": "Tana del relitto"}
DIFFICULTIES = {"Acid Reign": "Regno dell'acido", "Raging Terror": "Terrore furioso", "Xenomania": "Xenomania"}

UI = {
    "Continue": "Continua", "Continue from mission": "Continua dalla missione", "with your saved equipment.": "con l'equipaggiamento salvato.",
    "Return to your current game.": "Torna alla partita in corso.", "Resume Game": "Riprendi", "Start": "Inizia",
    "Choose a difficulty and begin the solo campaign.": "Scegli la difficoltà e inizia la campagna in singolo.", "Extermination": "Sterminio",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "Caccia xenomorfi con una squadra di addestratori in tre missioni nella colonia.",
    "Survival": "Sopravvivenza", "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "Respingi ondate in Sopravvivenza classica o affronta cinque Regine in «La vendetta della Regina!».",
    "Custom Maps": "Mappe personalizzate", "Custom map support is planned for a future update.": "Le mappe personalizzate arriveranno con un futuro aggiornamento.",
    "Online Co-Op": "Cooperativa online", "Online Co-op": "Cooperativa online",
    "Host or join the full campaign or either Survival mode with a friend.": "Ospita o raggiungi un amico nella campagna o in una modalità Sopravvivenza.",
    "Load": "Carica", "Choose an end-of-mission save and restore your equipment and progress.": "Scegli un salvataggio di fine missione e recupera equipaggiamento e progressi.",
    "Options": "Opzioni", "Adjust graphics, display, audio, and controls.": "Grafica, schermo, audio e controlli.",
    "Enter Password": "Password", "Enter an original level password or cheat code.": "Inserisci una password del gioco originale o un trucco.",
    "Stats": "Statistiche", "Review campaign progress, Survival records, and achievements.": "Progressi, record di Sopravvivenza e obiettivi.",
    "Replays": "Replay", "Watch recorded gameplay and open its screenshots.": "Guarda le partite registrate e le loro schermate.",
    "Exit": "Esci", "Close Alien Trilogy and return to Windows.": "Chiudi Alien Trilogy e torna a Windows.",
    "F1: Options": "F1: Opzioni", "Arrow keys: select/change   Enter: confirm   Esc: back": "Frecce: scegli/cambia   Invio: conferma   Esc: indietro",
    "Victory": "Vittoria", "Campaign missions cleared": "Missioni completate", "Perfect": "Perfette", "Survival runs": "Partite di Sopravvivenza", "Wins": "Vittorie",
    "Survival kills": "Uccisioni in Sopravvivenza", "Deaths": "Morti", "Ammo used": "Munizioni usate", "Minutes played": "Minuti giocati", "Best score": "Punteggio migliore",
    "Best waves": "Più ondate", "Achievements": "Obiettivi", "Points": "Punti", "Saved replays": "Replay salvati",
    "Continue Extermination - Level": "Continua sterminio - livello", "3: Queen's Lair": "3: Tana della Regina", "Play Extermination": "Gioca sterminio",
    "Load Extermination": "Carica sterminio", "Back": "Indietro", "Continue Extermination": "Continua sterminio",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "Ripulisci tre ponti della colonia, recupera le piastrine dell'equipaggio e uccidi la Regina.",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "Riprendi dal livello di sterminio raggiunto (salvataggio separato da storia e cooperativa).",
    "Play the Extermination level saved in this slot.": "Gioca il livello di sterminio di questo slot.",
    "Save this Extermination level to this slot (you restart it from its beginning).": "Salva questo livello qui (ricomincerà dall'inizio).",
    "Save this Extermination level to one of Extermination's own slots.": "Salva questo livello in uno slot di sterminio.",
    "Load a level from Extermination's own save slots.": "Carica un livello dagli slot di sterminio.",
    "Play an Extermination level from one of its three save slots.": "Gioca un livello da uno dei tre slot.",
    "Extermination level": "Livello di sterminio", "saved to slot": "salvato nello slot",
    "Watch Replay": "Guarda replay", "Screenshots": "Schermate", "Older Replay": "Replay precedente", "Newer Replay": "Replay successivo",
    "Unlocked Achievements": "Obiettivi sbloccati", "All Achievements": "Tutti gli obiettivi", "Survival Run History": "Storico di Sopravvivenza",
    "Previous achievement": "Obiettivo precedente", "Next achievement": "Obiettivo successivo", "No recorded gameplay yet.": "Ancora nessuna partita registrata.",
    "No achievements unlocked yet.": "Ancora nessun obiettivo.", "points": "punti", "Unlocked": "Sbloccato", "Locked": "Bloccato", "/101 unlocked": "/101 sbloccati",
    "No Survival runs recorded.": "Ancora nessuna partita di Sopravvivenza.", "Run History": "Storico", "Previous run": "Partita precedente", "Next run": "Partita successiva",
    "Main menu": "Menu principale", "Play the selected recorded mission or Survival run.": "Riproduci la registrazione scelta.",
    "Open the screenshot folder for this replay.": "Apri la cartella delle schermate di questo replay.", "Select an older recording.": "Registrazione precedente.",
    "Select a more recent recording.": "Registrazione successiva.", "Browse the achievements you have earned.": "Vedi i tuoi obiettivi.",
    "Browse the full achievement list and its requirements.": "Vedi tutti gli obiettivi e i requisiti.",
    "Review kills, accuracy, waves, and score for each recorded run.": "Uccisioni, precisione, ondate e punti di ogni partita.",
    "View the previous achievement in this list.": "Obiettivo precedente dell'elenco.", "View the next achievement in this list.": "Obiettivo successivo dell'elenco.",
    "View an older Survival run.": "Partita di Sopravvivenza precedente.", "View a more recent Survival run.": "Partita di Sopravvivenza successiva.",
    "No screenshots for this replay yet.": "Ancora nessuna schermata di questo replay.", "Could not open the screenshots folder.": "Impossibile aprire la cartella delle schermate.",
    "Replay data could not be played.": "Impossibile riprodurre il replay.", "Replay recording stopped": "Registrazione interrotta",
    "Arena": "Arena", "Xeno Skulls": "Teschi xeno", "Play Classic Survival": "Sopravvivenza classica", "Play Queen's Revenge!": "La vendetta della Regina!",
    "Scoring Skulls": "Teschi del punteggio", "Fun Skulls": "Teschi del divertimento", "ON": "SÌ", "OFF": "NO", "No score": "Senza punti",
    "Survive ten waves and defeat the final Queen in the selected arena.": "Sopravvivi a dieci ondate e uccidi la Regina finale nell'arena scelta.",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "Alveare della colonia, Tana della fonderia o Tana del relitto.",
    "Start with all five weapons and defeat five Queens in one wave.": "Inizia con tutte e cinque le armi e uccidi cinque Regine in un'ondata.",
    "Choose modifiers for your next Survival run.": "Modificatori per la prossima partita.", "Increase the challenge for a higher final score.": "Più difficoltà per più punti.",
    "Change the rules for fun and disable scoring for the run.": "Cambia le regole per divertimento; la partita non dà punti.",
    "Enabling any Fun Skull makes the run unscored.": "Con un teschio del divertimento la partita non dà punti.",
    "Arena map unavailable": "Mappa dell'arena non disponibile", "White: start\nAmber: elevators": "Bianco: partenza\nAmbra: ascensori",
    "Missing arena files for": "Mancano i file dell'arena:", "Classic Survival": "Sopravvivenza classica", "Queen's Revenge!": "La vendetta della Regina!", "Campaign": "Campagna",
    "Host game": "Ospita partita", "Host IP": "IP dell'host", "Paste invitation code": "Incolla codice d'invito", "Invitation code: pasted": "Codice d'invito: incollato",
    "Join game": "Partecipa", "Difficulty": "Difficoltà", "TCP port": "Porta TCP", "Mode": "Modalità", "Mode: Campaign": "Modalità: campagna",
    "Mode: Classic Survival": "Modalità: sopravvivenza classica", "Mode: Queen's Revenge!": "Modalità: la vendetta della Regina!", "Start session": "Avvia sessione",
    "Copy invitation code": "Copia codice d'invito", "Leave lobby": "Lascia la lobby", "Ready - waiting": "Pronto - in attesa", "Ready": "Pronto",
    "Scores": "Punteggi", "Exit to main menu": "Menu principale", "Return to co-op lobby": "Torna alla lobby", "Disconnect": "Disconnetti", "TEAM SCORE": "PUNTI SQUADRA",
    "Open a lobby using the selected mode and arena.": "Apri una lobby con la modalità e l'arena scelte.", "Choose the campaign or a Survival mode.": "La campagna o una modalità Sopravvivenza.",
    "Enter the host's IP address before joining.": "Inserisci l'IP dell'host prima di partecipare.",
    "Connect using the host's address, TCP port, and invitation code.": "Connettiti con l'indirizzo, la porta TCP e il codice dell'host.",
    "Set the connection port. Both players must use the same port.": "Porta di connessione. Entrambi i giocatori devono usare la stessa.",
    "Start the selected mode once your teammate is ready.": "Avvia la modalità quando il compagno è pronto.",
    "Copy the session invitation to share with your teammate.": "Copia l'invito per il tuo compagno.",
    "Close your connection and return to the main menu.": "Chiudi la connessione e torna al menu.",
    "You are ready. The host can start the campaign.": "Sei pronto. L'host può iniziare.", "Tell the host you are ready to play.": "Avvisa l'host che sei pronto.",
    "View the team's points, kills, and deaths.": "Punti, uccisioni e morti della squadra.", "Return to the lobby with your teammate after the campaign.": "Torna alla lobby dopo la campagna.",
    "Leave the co-op session and return to the main menu.": "Esci dalla cooperativa e torna al menu.",
    "The host advances after a pass or retries a failed mission.": "L'host prosegue se la missione riesce o la ripete se fallisce.",
    "Paste the invitation code shared by the host.": "Incolla il codice dell'host.", "Set the difficulty for the next hosted campaign.": "Difficoltà della prossima campagna che ospiti.",
    "Type the host IPv4 address. Enter to finish.": "Scrivi l'IPv4 dell'host. Invio per finire.", "Type TCP port (1-65535). Enter to finish.": "Scrivi la porta TCP (1-65535). Invio per finire.",
    "Unavailable during co-op": "Non disponibile in cooperativa", "Cheats unavailable in co-op": "Trucchi non disponibili in cooperativa",
    "Cheats are disabled during online co-op.": "I trucchi sono disattivati in cooperativa.",
    "9mm Pistol": "Pistola 9 mm", "Shotgun": "Fucile a pompa", "Flamethrower": "Lanciafiamme", "Pulse Rifle": "Fucile a impulsi", "Smart Gun": "Smartgun", "Smartgun": "Smartgun",
    "Pulse rifle": "Fucile a impulsi", "Pistol": "Pistola", "9mm automatic": "Automatica 9 mm", "Batteries": "Batterie", "Mission": "Missione", "Save Game": "Salva",
    "Load Game": "Carica", "Exit Game": "Esci dal gioco", "Selected": "Impugnata", "Available": "Disponibile", "Not available": "Non disponibile", "Ammunition": "Munizioni",
    "Clips": "Caricatori", "Inspect this weapon and equip it if you own it.": "Esamina l'arma e impugnala se ce l'hai.",
    "Check available batteries and use one on a nearby compatible panel.": "Controlla le batterie e usane una su un pannello vicino.",
    "Review mission objectives and the map if you have the Auto Mapper.": "Obiettivi della missione e mappa, se hai l'automappa.",
    "End the current session and return to the title screen.": "Termina la partita e torna alla schermata del titolo.", "Return to the title screen.": "Torna alla schermata del titolo.",
    "Open the confirmation to quit Alien Trilogy.": "Esci da Alien Trilogy.", "batteries available": "batterie disponibili", "Weapon not available": "Arma non disponibile",
    "You have not collected this weapon.": "Non hai ancora quest'arma.",
    "Retry Mission": "Ripeti missione", "Quit Game": "Esci dal gioco", "Continue game": "Continua", "Save game": "Salva",
    "MISSION ASSESSMENT": "RAPPORTO DI MISSIONE", "Aliens": "Alieni", "ENTER PASSWORD": "PASSWORD", "LEVEL PASSWORD": "PASSWORD DEL LIVELLO",
    "MISSION COMPLETE": "MISSIONE COMPIUTA", "MISSION FAILED": "MISSIONE FALLITA", "Required": "Richiesto",
    "Continue to the mission result options.": "Vai alle opzioni di fine missione.", "Reveal the full mission statistics.": "Mostra tutte le statistiche.",
    "Restart the failed mission from its entrance.": "Ricomincia la missione fallita dall'inizio.", "Proceed to the next mission.": "Passa alla missione successiva.",
    "Choose a slot for your mission progress and equipment.": "Scegli uno slot per progressi ed equipaggiamento.", "Progress and carried loot saved.": "Progressi ed equipaggiamento salvati.",
    "Enter": "Conferma", "Submit the entered level password or cheat code.": "Conferma la password o il trucco.", "CHEATS ACTIVATED": "TRUCCHI ATTIVATI",
    "INVALID PASSWORD": "PASSWORD ERRATA", "Progress not saved": "Progressi non salvati", "Continue without saving": "Continua senza salvare",
    "Your progress is not saved. Quitting before your next save loses this mission.": "I progressi non sono salvati. Se esci prima di salvare, perderai questa missione.",
    "Player indestructible: On": "Invincibile: sì", "Player indestructible: Off": "Invincibile: no", "Unlimited ammunition: On": "Munizioni infinite: sì",
    "Unlimited ammunition: Off": "Munizioni infinite: no", "Gimme weapons": "Tutte le armi", "Starting level": "Livello iniziale", "Player indestructible": "Invincibile",
    "Toggle protection from damage.": "Attiva o no la protezione dai danni.", "Unlimited ammunition": "Munizioni infinite", "Toggle unlimited ammunition.": "Attiva o no le munizioni infinite.",
    "Grant all weapons.": "Ottieni tutte le armi.", "Choose which mission a new campaign starts on.": "Missione iniziale di una nuova campagna.",
    "Manage the cheats unlocked by password.": "Gestisci i trucchi sbloccati con le password.",
    "SFX and music": "Effetti e musica", "Controls": "Controlli", "Camera Sway": "Oscillazione visuale", "Graphics": "Grafica", "Credits": "Riconoscimenti",
    "Language": "Lingua", "Cheats": "Trucchi", "Volume": "Volume", "Difficulty (Locked)": "Difficoltà (bloccata)", "Camera Sway: On": "Oscillazione visuale: sì",
    "Camera Sway: Off": "Oscillazione visuale: no", "Choose the language the game is shown in. Language packs go in the languages folder.": "Lingua del gioco. I pacchetti di lingua vanno nella cartella «languages».",
    "Adjust sound effects, music, and headphone audio.": "Effetti sonori, musica e audio per cuffie.", "Set keyboard, mouse, and controller inputs.": "Tastiera, mouse e controller.",
    "Choose the default difficulty for a new campaign.": "Difficoltà di una nuova campagna.", "Toggle camera and weapon movement while walking or running.": "Movimento della visuale e dell'arma camminando o correndo.",
    "Set the display mode, rendering quality, and frame rate.": "Modalità schermo, qualità e fotogrammi al secondo.",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Riconoscimenti di Alien Trilogy: Remastered e del gioco originale.",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "Scorri: Alien Trilogy: Remastered, poi l'originale.",
    "Return to the main menu.": "Torna al menu principale.", "Return to the previous menu.": "Torna al menu precedente.",
    "Difficulty stays locked for the current campaign.": "In questa campagna la difficoltà non cambia.", "Difficulty is locked for this campaign.": "La difficoltà di questa campagna è bloccata.",
    "selected for the next mission": "scelta per la prossima missione", "Select the easiest campaign difficulty.": "La difficoltà più facile.",
    "Select the standard campaign difficulty.": "La difficoltà normale.", "Select the hardest campaign difficulty.": "La difficoltà più difficile.",
    "Save anywhere: On": "Salvataggio libero: sì", "Save anywhere: Off": "Salvataggio libero: no", "Save anywhere": "Salvataggio libero",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "Salva e carica la campagna quando vuoi dal menu di pausa (F5 salva, F8 carica). «No» mantiene il salvataggio originale.",
    "Save State": "Salva stato", "Load State": "Carica stato", "Save the game exactly as it is now.": "Salva la partita così com'è.",
    "Return to a moment you saved.": "Torna a un momento salvato.", "Save the game exactly as it is now to this slot.": "Salva la partita così com'è in questo slot.",
    "Return to the moment saved in this slot.": "Torna al momento di questo slot.", "Save anywhere is off (Options)": "Il salvataggio libero è disattivato (Opzioni)",
    "Save states are for the solo campaign only": "Solo nella campagna in singolo", "Cannot save now": "Impossibile salvare ora", "Cannot save while dead": "Impossibile salvare da morto",
    "Cannot save with a facehugger attached": "Impossibile salvare con un facehugger in faccia", "This slot has no save state": "Questo slot è vuoto",
    "This save state is from another version of the game": "Salvataggio di un'altra versione del gioco", "This save state is damaged": "Salvataggio danneggiato",
    "This file is not a save state": "Questo file non è un salvataggio", "The saved mission is not installed": "La missione salvata non è installata",
    "This save state is from a different map": "Salvataggio di un'altra mappa",
    "Fire": "Spara", "Grenade / secondary fire": "Granata / fuoco secondario", "Use": "Usa", "Next weapon": "Arma successiva", "Previous weapon": "Arma precedente",
    "Sprint": "Corsa", "Objectives": "Obiettivi", "Auto mapper": "Automappa", "Auto Mapper": "Automappa", "Pause": "Pausa", "Forward": "Avanti", "Backward": "Indietro",
    "Strafe left": "Passo a sinistra", "Strafe right": "Passo a destra", "Restart": "Ricomincia", "Left mouse": "Tasto sinistro", "Right mouse": "Tasto destro",
    "Middle mouse": "Tasto centrale", "Mouse sensitivity": "Sensibilità del mouse", "Invert mouse: On": "Inverti mouse: sì", "Invert mouse: Off": "Inverti mouse: no",
    "Invert mouse": "Inverti mouse", "Restore defaults": "Ripristina", "Controller settings": "Impostazioni controller",
    "Choose a new keyboard or mouse input for this action.": "Scegli un tasto o un pulsante del mouse per questa azione.", "Press a key or mouse button. Esc cancels.": "Premi un tasto o un pulsante. Esc annulla.",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "Velocità di rotazione della visuale col mouse. Scendi sotto 1.0 per i mouse ad alti DPI.", "Reverse vertical mouse look.": "Inverti l'asse verticale del mouse.",
    "Reset the controls to their default settings.": "Ripristina i controlli.", "Adjust controller aim, vibration, and button bindings.": "Mira, vibrazione e pulsanti del controller.",
    "Controller: On": "Controller: sì", "Controller: Off": "Controller: no", "Horizontal sensitivity": "Sensibilità orizzontale", "Vertical sensitivity": "Sensibilità verticale",
    "Invert look: On": "Inverti visuale: sì", "Invert look: Off": "Inverti visuale: no", "Stick deadzone": "Zona morta dello stick", "Vibration": "Vibrazione", "Vibration: Off": "Vibrazione: no",
    "Remap buttons": "Assegna pulsanti", "Test vibration": "Prova vibrazione", "Restore controller defaults": "Ripristina il controller", "Restore default layout": "Ripristina pulsanti",
    "No controller connected": "Nessun controller", "Controller": "Controller", "Enable or disable controller input.": "Attiva o no il controller.",
    "Adjust how fast the right stick turns the camera.": "Velocità di rotazione con lo stick destro.", "Adjust how fast the right stick looks up and down.": "Velocità verticale con lo stick destro.",
    "Invert look": "Inverti visuale", "Reverse vertical camera movement on the right stick.": "Inverti l'asse verticale dello stick destro.",
    "Set how far a stick must move before it responds.": "Corsa dello stick prima che risponda.", "Adjust controller rumble strength.": "Intensità della vibrazione.",
    "Choose a controller input for each action.": "Un pulsante per ogni azione.", "Play a short rumble on the connected controller.": "Breve vibrazione del controller.",
    "Reset controller settings and bindings.": "Ripristina impostazioni e pulsanti del controller.", "Reset controller bindings to the default layout.": "Ripristina i pulsanti.",
    "Assign a different controller input to this action.": "Assegna un altro pulsante a questa azione.", "Shows the currently detected controller.": "Controller rilevato.",
    "Testing vibration": "Prova vibrazione in corso", "Vibration is off": "La vibrazione è disattivata", "Press a button/trigger.": "Premi un pulsante o un grilletto.",
    "or Esc cancels.": "o Esc per annullare.", "Default layout restored": "Pulsanti ripristinati", "Navigate": "Muoviti", "Choose": "Scegli", "Assign": "Assegna",
    "Button assigned": "Pulsante assegnato", "Select": "Scegli", "Confirm": "Conferma", "Use / select": "Usa / scegli", "Resume": "Riprendi",
    "Controller disconnected": "Controller scollegato", "Vibration is unavailable on this controller connection": "Vibrazione non disponibile con questa connessione",
    "Hit vibration: Off": "Vibrazione ai colpi: no", "Hit vibration: Light": "Vibrazione ai colpi: leggera", "Hit vibration: Strong": "Vibrazione ai colpi: forte",
    "Hit vibration": "Vibrazione ai colpi", "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.": "Vibrazione quando vieni colpito: «forte» segue il danno, «leggera» è un impulso breve.",
    "Left stick": "Stick sinistro", "Right stick": "Stick destro", "D-pad up": "Croce su", "D-pad down": "Croce giù", "D-pad left": "Croce sinistra", "D-pad right": "Croce destra",
    "Sound Effects": "Effetti sonori", "Disc Music": "Musica del CD", "Spatial audio: Headphones": "Audio spaziale: cuffie", "Spatial audio: Stereo": "Audio spaziale: stereo",
    "Spatial audio": "Audio spaziale", "Adjust the volume of effects, weapons, and menu sounds.": "Volume di effetti, armi e menu.",
    "Adjust the volume of the original soundtrack.": "Volume della colonna sonora originale.", "Switch between headphone spatial audio and stereo.": "Audio spaziale per cuffie o stereo.",
    "Audio device could not start": "Impossibile avviare il dispositivo audio",
    "Display: Windowed": "Schermo: finestra", "Display: Borderless fullscreen": "Schermo: intero senza bordi", "Display: Fullscreen": "Schermo: intero",
    "Resolution": "Risoluzione", "Rendering: Full resolution": "Rendering: risoluzione piena", "Rendering: Performance": "Rendering: prestazioni", "Graphics API": "API grafica",
    "Software": "Software", "Field of view": "Campo visivo", "degrees": "gradi", "Aspect ratio": "Proporzioni", "Frame rate": "Fotogrammi al secondo",
    "Frame rate: Unlimited": "Fotogrammi al secondo: illimitati", "Vertical sync: On": "Sincronia verticale: sì", "Vertical sync: Off": "Sincronia verticale: no",
    "Antialiasing: Off (GPU only)": "Antialiasing: no (solo GPU)", "Antialiasing": "Antialiasing", "Antialiasing: Off": "Antialiasing: no", "Monitor": "Monitor",
    "Primary display": "Monitor principale", "Texture filtering: Nearest (software)": "Filtro texture: nessuno (software)", "Texture filtering: Bilinear": "Filtro texture: bilineare",
    "Texture filtering: Nearest (original)": "Filtro texture: nessuno (originale)", "Performance display: On (F10)": "Indicatore prestazioni: sì (F10)",
    "Performance display: Off (F10)": "Indicatore prestazioni: no (F10)", "Crosshair: Off": "Mirino: no", "Crosshair: Static": "Mirino: fisso",
    "HD textures: On": "Texture HD: sì", "HD textures: Off": "Texture HD: no", "HD textures": "Texture HD", "HD Texture Pack": "Pacchetto texture HD",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "Usa il pacchetto di texture HD di ElectronicRave, nella cartella «textures». Richiede il rendering GPU. «No» mantiene le texture originali.",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "Le texture HD richiedono DirectX 11, DirectX 12 o Vulkan",
    "Free look: On": "Visuale libera: sì", "Free look: Off": "Visuale libera: no", "Free look": "Visuale libera", "Look (hold)": "Guarda (tieni premuto)",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "Guarda in alto e in basso col mouse o lo stick destro. «No» è l'originale: tieni premuto «Guarda» e usa Avanti/Indietro.",
    "CRT filter: Off": "Filtro CRT: no",
    "CRT filter: Game": "Filtro CRT: gioco",
    "CRT filter: Map": "Filtro CRT: mappa",
    "CRT filter: Both": "Filtro CRT: entrambi",
    "CRT filter": "Filtro CRT",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "Linee di scansione e bordi morbidi di un tubo catodico sul gioco, sulla mappa o su entrambi, come un vecchio televisore.",
    "Draw distance: Original": "Distanza visiva: originale",
    "Draw distance: Far": "Distanza visiva: lontana",
    "Draw distance: Farther": "Distanza visiva: più lontana",
    "Draw distance: Farthest": "Distanza visiva: massima",
    "Draw distance": "Distanza visiva",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "Fin dove i livelli restano illuminati prima di sfumare nel nero. «Originale» è la breve dissolvenza del gioco originale.",
    "Always run: On": "Corsa automatica: sì",
    "Always run: Off": "Corsa automatica: no",
    "Always run": "Corsa automatica",
    "Run without holding Sprint. Holding Sprint then walks instead.": "Corri senza tenere premuto «Corsa». Tenendolo premuto, invece, cammini.",
    "Enemy flinching: Original": "Sussulti nemici: originale",
    "Enemy flinching: Reduced": "Sussulti nemici: ridotti",
    "Enemy flinching": "Sussulti nemici",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "«Ridotti»: i nemici sussultano a un colpo su quattro invece che a ogni colpo, il fuoco continuo non può più bloccarli. Il danno non cambia.",
    "Mouse 4": "Tasto mouse 4",
    "Mouse 5": "Tasto mouse 5",
    "Wheel up": "Rotella su",
    "Wheel down": "Rotella giù",
    "Restart Mission": "Ricomincia missione",
    "Start this mission again from its entrance, with the equipment you brought into it.": "Ricomincia questa missione dall'inizio, con l'equipaggiamento che avevi all'ingresso.",
    "Scroll the briefing with Up/Down or the mouse wheel.": "Scorri il briefing con Su/Giù o la rotella del mouse.",
    "Record replays: On": "Registra replay: sì",
    "Record replays: Off": "Registra replay: no",
    "Record replays": "Registra replay",
    "Delete Replay": "Elimina replay",
    "Delete All Replays": "Elimina tutti i replay",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "Registra ogni missione e partita Sopravvivenza per rivederle da questa pagina. «No» risparmia spazio su disco.",
    "Delete this replay for good. Its screenshots are kept.": "Elimina definitivamente questo replay. Gli screenshot restano.",
    "Keep this replay.": "Tieni questo replay.",
    "Delete every replay for good. Screenshots are kept.": "Elimina definitivamente tutti i replay. Gli screenshot restano.",
    "Keep your replays.": "Tieni i tuoi replay.",
    "Replay deleted": "Replay eliminato",
    "All replays deleted": "Tutti i replay eliminati",
    "The replay could not be deleted": "Impossibile eliminare il replay",
    "Weapon switch: Original": "Cambio arma: originale",
    "Weapon switch: Fast": "Cambio arma: rapido",
    "Weapon switch": "Cambio arma",
    "Level fades: On": "Dissolvenze livello: sì",
    "Level fades: Off": "Dissolvenze livello: no",
    "Level fades": "Dissolvenze livello",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "«Originale» abbassa l'arma fuori vista e alza la successiva, come l'originale. «Rapido» cambia all'istante.",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "Dissolvenza all'inizio del livello, e giro nell'ascensore mentre sfuma all'uscita. «No» carica all'istante.",
    "Brightness": "Luminosità", "# (original)": "# (originale)",
    "Contrast": "Contrasto",
    "Gamma": "Gamma",
    "Highlights": "Luci",
    "Midtones": "Mezzitoni",
    "Shadows": "Ombre",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "Accentua o ammorbidisce la differenza tra scuro e chiaro. 0 è l'originale.",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "Schiarisce o scurisce il centro della gamma senza toccare nero e bianco. 0 è l'originale.",
    "Brighten or dim the lightest parts. 0 is the original.": "Schiarisce o attenua le parti più chiare. 0 è l'originale.",
    "Brighten or dim the middle shades. 0 is the original.": "Schiarisce o attenua i mezzitoni. 0 è l'originale.",
    "Lift or deepen the darkest parts. 0 is the original.": "Schiarisce o scurisce le parti più scure. 0 è l'originale.",
    "Keep these settings and return to Graphics.": "Mantieni queste impostazioni e torna a Grafica.",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "Luminosità, contrasto, gamma, luci, mezzitoni e ombre, con il gioco visibile dal vivo mentre li cambi.",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "Schiarisce o scurisce i livelli. 5 è l'originale; l'interfaccia non cambia.",
    "Reload": "Ricarica",
    "Crosshair: Reactive": "Mirino: dinamico", "Crosshair": "Mirino", "Damage flash: On": "Lampo di danno: sì", "Damage flash: Off": "Lampo di danno: no",
    "Damage flash": "Lampo di danno", "Flash the edges of the screen red when you are hurt. Off keeps the original look.": "I bordi dello schermo diventano rossi quando vieni colpito. «No» mantiene l'aspetto originale.",
    "Display": "Schermo", "Switch between windowed, borderless fullscreen, and fullscreen.": "Finestra, schermo intero senza bordi o schermo intero.",
    "Choose the game's display resolution.": "Risoluzione del gioco.", "Rendering": "Rendering",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "Risoluzione piena, o rendering leggero in modalità prestazioni.",
    "Choose a renderer. Restart the game to apply the change.": "Scegli il renderer. Si applica al riavvio.",
    "Adjust how much of the world is visible. HUD size stays the same.": "Quanto mondo si vede. L'interfaccia non cambia dimensione.", "Choose the shape of the gameplay area.": "Forma dell'area di gioco.",
    "Set a maximum frame rate or allow unlimited FPS.": "Limite di fotogrammi, o nessun limite.", "Vertical sync": "Sincronia verticale",
    "Sync presentation to the monitor to reduce tearing.": "Sincronizza col monitor per evitare lo strappo.", "Smooth geometry edges with MSAA on a GPU renderer.": "Bordi più morbidi con l'MSAA (GPU).",
    "Choose which monitor displays the game.": "Monitor del gioco.", "Texture filtering": "Filtro texture",
    "Choose sharp original pixels or smoother bilinear textures.": "Pixel nitidi originali o texture sfumate.", "Performance display": "Indicatore prestazioni",
    "Show or hide FPS and frame time. You can also press F10.": "Mostra i fotogrammi al secondo. Anche con F10.",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "Dinamico: un mirino per arma che si allarga quando spari e ti muovi e diventa rosso su un bersaglio.",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "Il filtro bilineare richiede DirectX 11, DirectX 12 o Vulkan",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "L'MSAA richiede DirectX 11, DirectX 12 o Vulkan", "Restart the game to apply the graphics API.": "Riavvia il gioco per cambiare l'API grafica.",
    "Display mode unavailable. Using borderless fullscreen.": "Modalità non disponibile. Si usa lo schermo intero senza bordi.", "Auto": "Auto",
    "No": "No", "Yes": "Sì", "Slot": "Slot", "- Empty": "- vuoto", "- Level": "- livello", "Empty": "Vuoto", "This slot is empty.": "Questo slot è vuoto.",
    "No valid progress save is available.": "Nessun salvataggio valido.", "Could not save to this slot.": "Impossibile salvare qui.",
    "Load campaign progress and equipment from this slot.": "Carica progressi ed equipaggiamento da questo slot.", "Save the next mission and your carried equipment to this slot.": "Salva qui la prossima missione e l'equipaggiamento.",
    "Replace the current mission and choose a difficulty for a new campaign.": "Lascia la partita e scegli la difficoltà di una nuova campagna.",
    "Keep your current campaign.": "Continua la campagna attuale.", "Restart this mission from its entrance.": "Ricomincia questa missione dall'inizio.",
    "Keep playing from your current position.": "Continua da dove sei.", "Close the game. Progress since your last save will be lost.": "Chiudi il gioco. Perderai i progressi dall'ultimo salvataggio.",
    "Cancel and return to the previous screen.": "Annulla e torna indietro.", "Close the map and return to the game.": "Chiudi la mappa e torna al gioco.",
    "Eggs": "Uova", "Facehuggers": "Facehugger", "Chestbursters": "Chestburster", "Bambi aliens": "Alieni bambi", "Warriors": "Guerrieri", "Queen": "Regina",
    "Ceiling aliens": "Alieni del soffitto", "Colonists": "Coloni", "Guards": "Guardie", "Soldiers": "Soldati", "Synthetics": "Sintetici", "Handlers": "Addestratori",
    "Explosive barrels": "Barili esplosivi", "Crates": "Casse", "Reinforced barricades": "Barricate rinforzate", "Control panels": "Pannelli di controllo",
    "Doors unlocked": "Porte aperte", "Lifts activated": "Ascensori attivati", "ID tags": "Piastrine", "Objective type": "Tipo di obiettivo",
    "Complete the mission objectives and reach the extraction point.": "Completa gli obiettivi e raggiungi il punto di estrazione.",
    "Mission objectives incomplete — press B": "Obiettivi incompleti – premi B", "Extraction complete": "Estrazione completata",
    "Seismic charges": "Cariche sismiche", "Battery": "Batteria", "Night vision goggles": "Visore notturno", "9mm ammunition clip": "Caricatore 9 mm",
    "Shotgun cartridges": "Cartucce per fucile a pompa", "Pulse rifle clip": "Caricatore per fucile a impulsi", "Grenades": "Granate", "Flamethrower fuel": "Carburante per lanciafiamme",
    "Flamethower fuel": "Carburante per lanciafiamme", "Smartgun ammunition": "Munizioni per smartgun", "Identity tag": "Piastrina", "Hypo pack": "Kit ipodermico",
    "Hypo Pack": "Kit ipodermico", "Acid vest": "Giubbotto antiacido", "Body suit": "Tuta protettiva", "Medikit": "Medikit", "MediKit": "Medikit", "DermPatch": "Cerotto dermico",
    "Boots": "Stivali", "Protective boots": "Stivali protettivi", "Adrenaline": "Adrenalina", "Adreneline burst": "Scarica di adrenalina", "Shoulder lamp": "Lampada da spalla",
    "Shoulder Lamp": "Lampada da spalla", "Night Vision": "Visione notturna", "Item": "Oggetto", "none": "nessuno",
    "Steam valve closed": "Valvola del vapore chiusa", "Flame jet shut down": "Getto di fiamme spento", "Invalid level action": "Azione non valida",
    "Power or another switch is required": "Serve corrente o un altro interruttore", "Battery required": "Serve una batteria", "Panel already activated": "Pannello già attivato",
    "Lift requires another switch": "L'ascensore richiede un altro interruttore", "This level mechanism is not integrated yet": "Questo meccanismo non funziona ancora",
    "No action linked to this panel": "Questo pannello non controlla nulla", "Panel activated": "Pannello attivato", "Panel inactive": "Pannello inattivo", "Door activated": "Porta aperta",
    "Door powered up": "Porta alimentata", "Door locked": "Porta chiusa", "Lift activated": "Ascensore attivato",
    "Activate the linked power or battery panel": "Attiva il pannello di corrente o batteria collegato", "Shoulder lamp recharged.": "Lampada da spalla ricaricata.",
    "No shoulder lamp collected.": "Non hai la lampada da spalla.", "Auto Mapper not collected in this level": "Non hai l'automappa in questo livello", "No ammo available": "Niente munizioni",
    "rounds available": "colpi", "No pulse rifle grenades": "Niente granate per fucile a impulsi", "No seismic charges": "Niente cariche sismiche", "Lethal surface": "Superficie letale",
    "Molten surface damage": "Danno da metallo fuso", "Corrosive surface damage": "Danno da acido", "Restarted": "Ricominciato", "Resumed gameplay": "Partita ripresa",
    "Achievement unlocked": "Obiettivo sbloccato", "ALARM": "ALLARME", "Enter: mission assessment": "Invio: rapporto di missione", "Mission brief": "Briefing",
    "Incoming data transfer ...": "Ricezione dati ...", "Reveal briefing": "Mostra briefing", "Hit Enter to Continue...": "Premi Invio per continuare...", "Loading data": "Caricamento dati",
    "Game Over": "Fine partita", "Health": "Salute", "Armor": "Armatura", "RELOADING": "RICARICA", "Live enemies": "Nemici vivi",
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "DUE REGINE ABBATTUTE - RIFORNIMENTI LANCIATI", "THE QUEEN DESCENDS FROM HER THRONE.": "LA REGINA SCENDE DAL TRONO.",
    "THE QUEEN IS AGITATED.": "LA REGINA È AGITATA.", "THE QUEEN IS LIVID.": "LA REGINA È FURIOSA.", "THE QUEEN IS NOT PLEASED.": "LA REGINA NON È CONTENTA.",
    "Overrun": "Sopraffatto", "Could not save Survival run history.": "Impossibile salvare lo storico.", "LAST LIFE": "ULTIMA VITA", "QUEEN'S REVENGE!": "LA VENDETTA DELLA REGINA!",
    "LEVEL CLEARED": "LIVELLO RIPULITO", "ALL FIVE QUEENS DEFEATED": "TUTTE E CINQUE LE REGINE ABBATTUTE", "EVERY WAVE SURVIVED": "TUTTE LE ONDATE SUPERATE",
    "THE QUEEN IS DEAD": "LA REGINA È MORTA", "(UNSCORED)": "(SENZA PUNTI)", "Score": "Punti", "Kills": "Uccisioni", "Time": "Tempo", "Accuracy": "Precisione",
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "Quando le Camere delle uova saranno ripulite – ogni alieno, ogni piastrina –, l'ascensore d'uscita porterà la squadra alla Tana della Regina. Lì c'è uno smartgun. Uccidi la Regina.",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "TANA DELLA REGINA - PRENDI LO SMARTGUN E SPARA", "CREW ARCHIVES": "ARCHIVI DELL'EQUIPAGGIO",
    "QUARANTINE LOCKERS": "ARMADIETTI DI QUARANTENA", "RELAY CONTROL": "CONTROLLO RELÈ", "COOLANT MONITORING": "CONTROLLO REFRIGERANTE", "DEPARTURE LOUNGE": "SALA PARTENZE",
    "SHUTTLE SECURITY": "SICUREZZA NAVETTA", "RECOVER ALL ID TAGS FIRST": "PRIMA RECUPERA TUTTE LE PIASTRINE", "CLEAR THE DECK FIRST": "PRIMA RIPULISCI IL PONTE",
    "DEFEAT THE QUEEN BEFORE BOARDING": "UCCIDI LA REGINA PRIMA DI IMBARCARTI", "CREW ID TAG RECOVERED": "PIASTRINA RECUPERATA",
    "RECOVER THIS AREA'S ID TAGS FIRST": "PRIMA RECUPERA LE PIASTRINE DI QUEST'AREA", "CLEAR THIS AREA FIRST": "PRIMA RIPULISCI QUEST'AREA", "REVIVING HANDLER": "RIANIMAZIONE ADDESTRATORE",
    "HANDLER": "ADDESTRATORE", "IS BACK ON THEIR FEET": "È DI NUOVO IN PIEDI", "- ACCESS GRANTED": "- ACCESSO CONSENTITO", "ACCESS GRANTED": "ACCESSO CONSENTITO",
    "THE QUEEN IS DEAD - EXTRACTION INBOUND": "LA REGINA È MORTA - ESTRAZIONE IN ARRIVO", "EXTERMINATION COMPLETE - SHUTTLE AWAY": "STERMINIO COMPLETATO - LA NAVETTA PARTE",
    "KILL THE QUEEN": "UCCIDI LA REGINA", "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "PRENDI LO SMARTGUN - POI UCCIDI LA REGINA",
    "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "PONTE RIPULITO - ALL'ASCENSORE PER LA TANA DELLA REGINA", "DECK CLEAR - TO THE EXIT ELEVATOR": "PONTE RIPULITO - ALL'ASCENSORE D'USCITA",
    "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "PIASTRINE DELL'AREA RECUPERATE - ALL'ASCENSORE", "(THIS AREA)": "(QUEST'AREA)",
    "FACE THE ELEVATOR WALL, USE: BACK TO": "VERSO LA PARETE DELL'ASCENSORE, USA: TORNA A", "USE: OPEN": "USA: APRI",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "PIASTRINA DENTRO: SPARA ALLA CASSA", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "PIASTRINA DENTRO: SPARA ALL'ARMADIETTO",
    "USE: SEARCH BOX": "USA: PERQUISISCI LA CASSA", "USE: SEARCH LOCKER": "USA: PERQUISISCI L'ARMADIETTO", "USE: TAKE TAG": "USA: PRENDI LA PIASTRINA",
    "DOWN - HOLD USE TO REVIVE": "A TERRA - TIENI PREMUTO USA PER RIANIMARE", "DEFEAT THE QUEEN": "UCCIDI LA REGINA",
    "Photo mode": "Modalità foto", "PHOTO MODE - Press H to hide guides, Enter to capture": "MODALITÀ FOTO - H nasconde le guide, Invio scatta", "Photo saved": "Foto salvata",
    "Could not save screenshot": "Impossibile salvare la schermata", "- Paused (click to capture mouse)": "- In pausa (clicca per catturare il mouse)",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "REPLAY IN PAUSA   Spazio: riprendi   P: modalità foto   Esc: esci",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "REPLAY   Spazio: pausa   P: modalità foto   Esc: esci",
    "Roll": "Rollio", "Speed": "Velocità", "Filter": "Filtro", "Torch": "Torcia", "Grid": "Griglia", "Off": "No", "Thirds": "Terzi", "Depth of field": "Profondità di campo",
    "Depth of field: Off": "Profondità di campo: no", "Focus: centre of frame": "Fuoco: centro", "Capture": "Scatta", "Camera Speed": "Velocità visuale",
    "Grid: Off": "Griglia: no", "Grid: Rule of Thirds": "Griglia: regola dei terzi", "Grid: Crosshair & Frame": "Griglia: croce e cornice", "Studio Fill Light: ON": "Luce di riempimento: SÌ",
    "Studio Fill Light: OFF": "Luce di riempimento: NO", "Camera Roll Reset": "Rollio ripristinato", "Reset roll": "Ripristina rollio", "Normal": "Normale", "Noir (B&W)": "Noir (B/N)",
    "Motion Tracker (Phosphor)": "Rilevatore di movimento (fosfori)", "Surveillance (CCTV)": "Sorveglianza (telecamera)", "Hive Amber": "Ambra dell'alveare", "Sepia": "Seppia",
    "Predator Tint": "Tinta Predator", "Noir": "Noir", "Phosphor": "Fosfori", "CCTV": "Telecamera", "Sticks Fly / Look": "Stick: vola / guarda", "Down / Up": "Giù / su",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD vola   Spazio/C su/giù   Z/X rollio   R ripristina   [ ] zoom",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F filtro   G griglia   L torcia   . passo   , / profondità   Alt cursore col mouse",
    "H Hide UI   Enter Capture   Esc Exit": "H nascondi   Invio scatta   Esc esci",
    "Acid Skull": "Teschio dell'acido", "Crippled Skull": "Teschio dello storpio", "Broken Visor Skull": "Teschio del visore rotto", "Gun Malfunction Skull": "Teschio dell'inceppamento",
    "Exoskeleton Upgrade Skull": "Teschio dell'esoscheletro", "Trigger Finger Skull": "Teschio del grilletto facile", "Electric Boots Skull": "Teschio degli stivali elettrici",
    "Infinite Ammo Skull": "Teschio delle munizioni infinite", "Honey, I Shrunk The Kids Skull": "Teschio «Tesoro, mi si sono ristretti i ragazzi»", "Rocket Man Skull": "Teschio dell'uomo razzo",
    "Last Stand Skull": "Teschio dell'ultima resistenza", "No Resupply Skull": "Teschio senza rifornimenti", "Swarm Skull": "Teschio dello sciame",
    "Chain Reaction Skull": "Teschio della reazione a catena", "Facehugger Party Skull": "Teschio della festa dei facehugger", "Lucky Dip Skull": "Teschio della pesca a sorpresa",
    "Game Over, Man! Skull": "Teschio «È finita, amico!»",
    "Enemy acid deals twice the damage.": "L'acido nemico fa il doppio dei danni.", "Walk and sprint 25% slower.": "Cammini e corri il 25% più piano.",
    "Hides the gameplay HUD.": "Nasconde l'interfaccia di gioco.", "Firing uses twice the normal ammo.": "Sparare consuma il doppio delle munizioni.",
    "Xenos, the Queen, synths and humans have 25% more health.": "Xeno, Regina, sintetici e umani hanno il 25% di salute in più.",
    "Fire twice as fast.": "Spari il doppio più veloce.", "Walk and sprint twice as fast.": "Cammini e corri il doppio più veloce.", "Infinite ammo, charges and grenades.": "Munizioni, cariche e granate infinite.",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "Alcuni nemici sembrano grandi la metà o il doppio. Le zone di impatto non cambiano.",
    "Every gun fires grenades using its own ammo.": "Ogni arma spara granate con le sue munizioni.", "You have one life for the entire run.": "Una sola vita per tutta la partita.",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "Le scorte fisse partono piene e non si ricaricano. I nemici lasciano ancora bottino.",
    "25% more Xenos per wave. The active enemy limit stays the same.": "Il 25% di xeno in più per ondata. Il limite di nemici attivi non cambia.",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "Barili e granate hanno il 50% di probabilità di provocare un'altra esplosione.",
    "Some Xenos are replaced by facehuggers each wave.": "In ogni ondata alcuni xeno sono facehugger.",
    "Each wave equips a random weapon you own and gives you ammo for it.": "Ogni ondata ti dà un'arma tua a caso con le munizioni.",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "I nemici fanno il doppio dei danni. Punti x20 col teschio dell'esoscheletro.",
    "Hicks would approve...": "Hicks approverebbe...", "Relight my Fire...": "Riaccendi il mio fuoco...", "10x24mm caseless action.": "10x24 mm senza bossolo.", "Time for Payback!": "È l'ora della rivincita!",
    "This thing is crap!": "Questo affare fa schifo!", "Eat that!": "Beccati questo!", "Let it burn!": "Che bruci!", "Colonial Marines' finest!": "Il meglio dei Marine Coloniali!",
    "There's nothing left of 'em!": "Non è rimasto niente di loro!", "Nothing can phase me!": "Niente mi ferma!", "Tough as old boots!": "Duro come la suola!",
    "I'll never get that time back...": "Quel tempo non tornerà...", "Red... or white gloop mist": "Nebbia rossa... o bianca", "Green mush everywhere!": "Poltiglia verde ovunque!",
    "Well done you.": "Ben fatto.", "Hold the line!": "Tenete la linea!", "Hive cleaned out.": "Alveare ripulito.", "Into the furnace.": "Nella fornace.", "Forged in acid.": "Forgiato nell'acido.",
    "Nobody home...": "Non c'è nessuno...", "Scrap the lot of 'em!": "Tutti dallo sfasciacarrozze!", "Not a scratch.": "Neanche un graffio.", "Tour of duty.": "Servizio compiuto.",
    "Skull and bones.": "Teschio e ossa.", "Last Marine standing.": "L'ultimo marine in piedi.", "Better together.": "Meglio insieme.", "Bug stomper.": "Schiacciainsetti.",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "Prendi il fucile a pompa: sezione 1, livello 1 (Ingresso)",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "Prendi il lanciafiamme: sezione 1, livello 2 (Complesso esterno)",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "Prendi il fucile a impulsi: sezione 1, livello 4 (Laboratorio medico)",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "Prendi lo smartgun: sezione 2, livello 4 (Fonderia di piombo)",
    "Kill 50 enemies with the Pistol (resets upon death)": "Uccidi 50 nemici con la pistola (si azzera se muori)",
    "Kill 100 enemies with the Shotgun (resets upon death)": "Uccidi 100 nemici col fucile a pompa (si azzera se muori)",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "Uccidi 75 nemici col lanciafiamme (si azzera se muori)",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "Uccidi 200 nemici col fucile a impulsi (si azzera se muori)",
    "Kill 150 enemies with the Smartgun (resets upon death)": "Uccidi 150 nemici con lo smartgun (si azzera se muori)",
    "Reach 400 health or more": "Arriva a 400 di salute o più", "Reach 200 armour": "Arriva a 200 di armatura",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "Uccidi 10 guerrieri xenomorfi con la pistola (si azzera se muori)",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "Uccidi 15 soldati, sintetici o addestratori della Compagnia col fucile a pompa (si azzera se muori)",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "Uccidi 30 facehugger o chestburster con lo smartgun (si azzera se muori)",
    "Finish off an Alien Queen using the Pistol": "Finisci una Regina aliena con la pistola",
    "Survive 5 waves in the Colony Hive": "Sopravvivi a 5 ondate nell'Alveare della colonia", "Win the Colony Hive: all 10 waves and the Queen": "Vinci nell'Alveare della colonia: 10 ondate e la Regina",
    "Survive 5 waves in the Foundry Lair": "Sopravvivi a 5 ondate nella Tana della fonderia", "Win the Foundry Lair: all 10 waves and the Queen": "Vinci nella Tana della fonderia: 10 ondate e la Regina",
    "Survive 5 waves in the Derelict Lair": "Sopravvivi a 5 ondate nella Tana del relitto", "Win the Derelict Lair: all 10 waves and the Queen": "Vinci nella Tana del relitto: 10 ondate e la Regina",
    "Win a Survival arena without losing a life": "Vinci un'arena senza perdere vite", "Win all three Survival arenas": "Vinci tutte e tre le arene",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "Vinci un'arena con 3 o più teschi del punteggio",
    "Win a Survival arena with the Last Stand Skull on": "Vinci un'arena col teschio dell'ultima resistenza",
    "Win a Survival arena in online co-op (not yet available)": "Vinci un'arena in cooperativa online (non ancora disponibile)", "Kill 250 enemies in one Survival run": "Uccidi 250 nemici in una partita",
    "Start game": "Inizia", "Load game": "Carica", "Display credits": "Riconoscimenti", "Camera sway": "Oscillazione visuale", "Enter password": "Password",
    "Controller options": "Opzioni controller", "Music volume": "Volume musica", "Sound effects volume": "Volume effetti", "Video Mode": "Modalità video",
    "Secrets:": "Segreti:", "Mission:": "Missione:", "Aliens:": "Alieni:", "Game Saved": "Partita salvata", "SELECT CONTROL METHOD": "SCEGLI I CONTROLLI",
    "EXIT GAME": "ESCI DAL GIOCO", "CDDA VOLUME": "VOLUME MUSICA", "SFX VOLUME": "VOLUME EFFETTI", "ARE YOU SURE ?": "SEI SICURO?", "* Loading data *": "* Caricamento *",
    "Music": "Musica", "SFX": "Effetti", "Quit": "Esci", "Accept": "Accetta", "Delete": "Cancella", "NO": "NO", "YES": "SÌ", "None": "Nessuno",
}
COUNTED = {
    "NEXT WAVE IN #": "PROSSIMA ONDATA TRA #", "WAVE #/#": "ONDATA #/#", "ENEMIES #": "NEMICI #", "LIVES #": "VITE #", "SCORE #": "PUNTI #",
    "# WAVES, # LIVES": "# ONDATE, # VITE", "# LIVES LEFT": "RESTANO # VITE", "XENOS LEFT #": "XENO RIMASTI: #", "CREW ID TAGS # / #": "PIASTRINE DELL'EQUIPAGGIO # / #",
    "Section # Level #": "Sezione # livello #", "Section # - Level #": "Sezione # - livello #", "Section # Supply Drop #": "Sezione #, rifornimenti #",
    "# batteries available": "# batterie disponibili", "Batteries #": "Batterie #", "Kills #": "Uccisioni #", "# Available": "# disponibili", "Ammunition #": "Munizioni #",
    "Ammunition #   Clips #": "Munizioni #   Caricatori #", "#/# unlocked": "#/# sbloccati", "# points": "# punti", "Mission: #%": "Missione: #%", "Required: #%": "Richiesto: #%",
    "Track #": "Traccia #", "Wave #": "Ondata #", "# degrees": "# gradi", "Slot #": "Slot #", "Slot # - Empty": "Slot # - vuoto", "Slot # - Level #": "Slot # - livello #",
    "Extermination level # saved to slot #": "Livello di sterminio # salvato nello slot #",
    "State saved to slot #": "Stato salvato nello slot #", "State loaded from slot #": "Stato caricato dallo slot #",
}
TITLES = {
    "OPTIONS": "OPZIONI", "GRAPHICS": "GRAFICA", "VOLUME": "VOLUME", "CONTROLS": "CONTROLLI", "CONTROLLER": "CONTROLLER", "CONTROLLER-BINDINGS": "PULSANTI DEL CONTROLLER",
    "DIFFICULTY": "DIFFICOLTÀ", "NEW-DIFFICULTY": "DIFFICOLTÀ", "SURVIVAL": "SOPRAVVIVENZA", "COOP": "COOPERATIVA", "COOP-LOBBY": "LOBBY", "COOP-PAUSE": "PAUSA",
    "COOP-SCORES": "PUNTEGGI", "COOP-RESULTS": "RISULTATI", "STATS": "STATISTICHE", "ACHIEVEMENTS": "OBIETTIVI", "UNLOCKED ACHIEVEMENTS": "OBIETTIVI SBLOCCATI",
    "REPLAYS": "REPLAY", "COLONY ISOLATION": "STERMINIO", "EXTERMINATION LOAD": "CARICA STERMINIO", "EXTERMINATION SAVE": "SALVA STERMINIO", "LOAD": "CARICA",
    "SAVE": "SALVA", "PASSWORD": "PASSWORD", "CONFIRM": "ESCI", "NEW-CONFIRM": "NUOVA PARTITA", "RESTART-CONFIRM": "RICOMINCIARE?", "CHEATS": "TRUCCHI", "CREDITS": "RICONOSCIMENTI",
    "MISSION": "MISSIONE", "MAP": "MAPPA", "SURVIVAL RESULTS": "RISULTATI SOPRAVVIVENZA", "SURVIVAL-HISTORY": "STORICO SOPRAVVIVENZA",
    "STATE SAVE": "SALVA STATO", "STATE LOAD": "CARICA STATO", "PROGRESS NOT SAVED": "NON SALVATO",
}

DUMP = """&0Qui puoi rifornire il tuo arsenale,
&0ma possiamo restare in volo solo
&160 secondi&0: la zona sta per
&0autodistruggersi.
#
&0Armati prima che ti portiamo via."""
TUNNELS = """&0Abbiamo fermato i ventilatori per un
&0attimo. Entra e armati con la scorta
&0nascosta dai detenuti.
#
&0Calcoliamo che hai &160 secondi&0."""
INORGANICS = """&0Abbiamo rilevato altri materiali
&0inorganici nella nave d'ossa.
&0Pensiamo che siano munizioni.
#
&0Hai &145 secondi&0 per entrare e
&0rifornirti prima che ti portiamo
&0via da questa zona pericolosa."""
BRIEFINGS = {
    "1.1.1": ("Ingresso", """&0Libera l'ingresso per la squadra di
&0sbarco dei marine: togli le barricate
&0di casse e barili ed elimina gli
&1xenomorfi&0 che incontri.
#
&0I &1barili&0 sono protetti per il
&0trasporto: la tua 9 mm non li
&0scalfirà. Trova un altro modo."""),
    "1.1.2": ("Complesso esterno", """&0Trova la sala di distribuzione
&0principale e attiva i tre pannelli
&0di controllo. Così potrai entrare
&0più a fondo nella colonia.
#
&0Raccogli le &1cariche sismiche&0:
&0servono ad abbattere i &1muri
&1provvisori&0."""),
    "1.1.3": ("Deposito munizioni 1", DUMP), "1.1.4": ("Deposito munizioni 2", DUMP), "1.1.5": ("Deposito munizioni 3", DUMP),
    "1.2.2": ("Sale ricreative", """&0La riconquista della colonia procede
&0bene. Ma, come temevamo, il nostro
&0personale di &1sicurezza&0 è infetto
&0e va eliminato.
#
&0Accendi &1tutte le luci&0, distruggi
&0tutto ciò che vive e ritirati, così
&0porteremo via i corpi e torneremo
&0a occupare la zona."""),
    "1.3.1": ("Laboratorio medico", """&0Un'altra zona della colonia è
&0completamente infetta.
#
&0Elimina tutte le &1forme di vita
&1ostili&0 perché i marine possano
&0mettere in sicurezza la zona e
&0portare via i campioni sospetti.
#
&0Raccogli tutte le &1piastrine&0 per
&0confermare che nessuno abbia preso
&0campioni a nostra insaputa."""),
    "1.4.1": ("Garage", """&0Prima dell'infezione, alcuni coloni
&0tentarono di portare via campioni
&0a scopo di lucro, a quanto pare per
&0conto della Compagnia.
#
&0Tutte le casse passavano dal
&0garage. &1Distruggi tutte le casse e
&1il loro contenuto&0 per fermare
&0questo contrabbando."""),
    "1.5.4": ("Sottolivello atmosferico", """&0Questa sezione è il deposito ideale
&0di bozzoli xenomorfi e il confine di
&0quello che crediamo sia il nido
&0della Regina.
#
&0Furono inviati &1sintetici&0 a
&0proteggere i coloni, ma i coloni
&0sono tutti &1infetti&0. I &1sintetici&0
&0sono ancora di guardia. Eliminali
&0per arrivare alla tana."""),
    "1.5.5": ("Passerelle di sicurezza", """&0Qui puoi rifornire il tuo arsenale.
&0Il calore del processore è enorme e
&0può spegnere i motori. Resisteremo
&0solo &130 secondi&0."""),
    "1.6.1": ("Seminterrato atmosferico", """&0Trova i coloni rimasti e recupera
&0le loro &1piastrine&0 per misurare
&0velocità e portata dell'infezione.
#
&0Pensiamo che questi &1coloni&0 siano
&0ancora vivi. Perlustra la zona in
&0cerca dei nidi dove li tengono."""),
    "1.6.2": ("Tana della Regina", """&0Sembra che tu abbia trovato la
&1Regina&0. Eliminala, così potremo
&0cancellare ogni traccia di vita e
&0ripopolare la colonia.
#
&0Buona fortuna."""),
    "2.1.1": ("Alloggi", """&0La prigione è caduta per mano di un
&1nuovo&0 ceppo di xenomorfi.
#
&0Distruggi tutto ciò che vive e
&1cerca le scorte di armi&0 degli ex
&0detenuti. Niente deve fermarti."""),
    "2.1.2": ("Mensa", """&0Questa è una zona di massima
&0sicurezza.
#
&0Tutti i detenuti sono scomparsi.
&0Le loro &1piastrine&0 sono sparse in
&0tutta la sezione.
#
&1Recupera&0 tutte le &1piastrine&0 per
&0valutare a fondo le capacità di
&0questo nuovo ceppo."""),
    "2.1.3": ("Torre delle riunioni", """&0Ci serve l'accesso alla &1Torre delle
&1riunioni centrale&0. Per l'età dei
&0macchinari, molti pannelli delle
&0piattaforme sono lontani dai loro
&0meccanismi.
#
&1Abbassa tutti gli ascensori&0 e
&1apri tutte le porte&0 per avere
&0libero accesso a tutta la torre."""),
    "2.2.2": ("Fonderia di piombo", """&0Senza manutenzione, molti &1tubi del
&1gas in pressione&0 della fonderia
&0si sono deteriorati ed entrare è
&0molto pericoloso.
#
&0Trova i pannelli che alimentano i
&1getti di fiamme&0 e &1chiudi il gas&0."""),
    "2.4.2": ("Tunnel e condotti", TUNNELS), "2.4.3": ("Tunnel e condotti", TUNNELS),
    "2.3.1": ("Miniera e fusione", """&0Ancora una volta tutto indica un
&0piano illegale per portare campioni
&0sulla Terra a scopo di lucro. Una
&0cosa del tutto &1contraria&0 alla
&0religione della prigione.
#
&1Distruggi tutte le casse&0 che
&0possono contenere campioni e ogni
&0essere che ti sbarri la strada."""),
    "2.3.2": ("Controllo fornaci", """&0Calore e pressione hanno fatto
&0scoppiare i tubi del vapore: la zona
&0è molto pericolosa.
#
&0Entra, trova i pannelli del &1vapore&0
&0e &1chiudilo&0 perché un'altra squadra
&0possa entrare senza pericolo."""),
    "2.6.2": ("Stampo di piombo", """&0Ti lasceremo in una zona abitata da
&0un &1ceppo canino&0 di xenomorfi. È
&0molto pericoloso e ha sventato ogni
&0tentativo di metterla in sicurezza.
#
&0Entra e &1apri tutte le zone&0
&0aprendo &1tutte le porte dai pannelli&0
&0della sala principale.
#"""),
    "2.6.3": ("Tana della Regina", """&0Abbiamo localizzato la Regina. Va
&0eliminata se vogliamo riaprire la
&0prigione ad altri detenuti.
#
&1Distruggi&0 lei e la &1sua prole&0,
&0così potremo cancellare ogni
&0traccia di quella cosa."""),
    "3.1.1": ("Tunnel", """&0Pensiamo che l'infezione sia partita
&0da questa &1nave d'ossa&0 abbandonata.
&0Va esplorata per scoprire l'origine
&0degli xenomorfi su questo pianeta.
#
&0Usa gli &1ascensori&0 biomeccanici e
&0fatti strada fino alla camera del
&0pilota."""),
    "3.2.1": ("Camera del pilota", """&0Da queste camere si raggiunge tutta
&0la nave d'ossa. Trova la &1camera
&1stagna attiva&0 per proseguire.
#
&0Da questo punto centrale, metti in
&0sicurezza ogni sezione perché le
&0nostre squadre possano entrare."""),
    "3.3.1": ("Canyon e catacombe", """&0In un precedente tentativo di
&0controllare questa zona, sono fuggiti
&0ceppi &1canini&0 di xenomorfi.
#
&0Cerca le tane nascoste dove si
&0rifugiano e &1distruggi quegli
&1xenomorfi&0."""),
    "3.2.2": ("Camera del pilota", """&0Ben fatto. Sei tornato al centro
&0della nave e hai aperto &1un'altra
&1camera stagna&0.
#
&0Non perdere tempo. Restano zone da
&0mettere in sicurezza e il tempo
&0stringe."""),
    "3.5.1": ("Segreti", """&0L'ultima squadra di sbarco è stata
&0catturata e infettata. Trovali e
&0uccidili prima che generino altri
&0come loro.
#
&0Raccogli le loro &1piastrine&0 come
&0prova che ognuno è stato &1eliminato&0."""),
    "3.5.2": ("Inorganici 1", """&0Abbiamo rilevato materiali
&0inorganici vicino a una zona di
&0xenomorfi adulti. Pensiamo che
&0siano munizioni.
#
&0Hai &145 secondi&0 per entrare e
&0rifornirti prima che ti portiamo via."""),
    "3.2.3": ("Camera del pilota", """&0Torni alla &1camera principale&0 della
&0nave. Il tuo impegno ha aperto
&0un'altra sezione da mettere in
&0sicurezza.
#
&0Purtroppo hai fatto entrare alcuni
&1xenomorfi&0. Meglio &1eliminarli&0
&0prima di proseguire."""),
    "3.7.1": ("Montacarichi", """&0Qui sono stati messi dei &1sintetici&0
&0per &1scoraggiare&0 i &1contrabbandieri&0
&0di campioni. Non possiamo più
&0ritirarli e uccidono a vista.
#
&0Secondo i nostri dati, la Compagnia
&0può permettersi di perdere questi...
&0dipendenti. &1Eliminali&0 per aprire
&0la zona."""),
    "3.5.3": ("Inorganici 2", INORGANICS),
    "3.2.4": ("Camera del pilota", """&0Torni alla camera principale della
&0nave. Si è aperta un'altra sezione.
&0Dal numero di guerrieri, devi essere
&0molto all'interno della nave d'ossa."""),
    "3.8.1": ("Camere delle uova", """&0Pensiamo che tu sia &1vicino&0 al vivaio
&1centrale&0, con uova sufficienti a
&0infettare qualsiasi colonia.
#
&1Distruggi&0 tutte le &1uova&0 per il
&0futuro di chi visiterà questo luogo
&0desolato."""),
    "3.2.5": ("Camera del pilota", """&0Ti avvicini alle ultime sezioni
&0della &1nave d'ossa&0. Attento:
&0secondo i nostri dati, una &1Regina&0
&0sta costruendo un nido.
#
&1Ripulisci la camera principale&0 da
&0ogni minaccia, così recupereremo il
&0pilota morto."""),
    "3.9.1": ("Tana della Regina", """&0Arriva l'ultimo compito.
#
&0Tutto finisce dove è cominciato.
#
&0&1Devi&0 farcela.
#"""),
}

if __name__ == "__main__":
    write_pack("it", "Italiano", UI, LEVELS, ARENAS, DIFFICULTIES, COUNTED, TITLES, BRIEFINGS,
               "Completa la sezione {section}, livello {level}: {name}",
               "Completa la sezione {section}, livello {level} ({name}) al 100%: uccisioni, segreti e obiettivi",
               "Completa la sezione {section}, livello {level} ({name}) a difficoltà «{difficulty}»",
               "Trova e completa la sezione {section}, rifornimenti {level}: {name}", "Italian")

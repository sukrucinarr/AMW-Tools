"""Write languages/fr.txt, the French language pack (see tools/pack_builder.py).

Usage: python tools/build_french_pack.py
"""
from pack_builder import write_pack

LEVELS = {
    "Entrance": "Entrée", "Outer Complex": "Complexe extérieur", "Recreation Rooms": "Salles de détente", "Medical Lab": "Labo médical",
    "Garage": "Garage", "Atmosphere Processor": "Processeur atmosphérique", "Atmosphere Basement": "Sous-sol atmosphérique",
    "Atmosphere Sub-level": "Niveau inférieur atmosphérique", "Queen's Lair": "Antre de la Reine", "Queen's Lair 1": "Antre de la Reine 1",
    "Queen's Lair 2": "Antre de la Reine 2", "Queen's Lair 3": "Antre de la Reine 3", "Ammunition Dump": "Dépôt de munitions",
    "Ammunition Dump 2": "Dépôt de munitions 2", "Ammunition Dump 3": "Dépôt de munitions 3", "Security Catwalks": "Passerelles de sécurité",
    "Living Quarters": "Quartiers", "Canteen": "Cantine", "Meeting Tower": "Tour de réunion", "Leadworks": "Fonderie de plomb",
    "Mining and Smelting": "Mine et fonte", "Furnace Controls": "Contrôle des fours", "Lead Mould": "Moule à plomb",
    "Tunnels and Ducts": "Tunnels et conduits", "Tunnels and Ducts 1": "Tunnels et conduits 1", "Tunnels and Ducts 2": "Tunnels et conduits 2",
    "Tunnels": "Tunnels", "Canyons and Catacombs": "Canyons et catacombes", "Secrets": "Secrets", "Drop Lifts": "Monte-charges",
    "Egg Chambers": "Chambres des œufs", "Inorganics 1": "Inorganique 1", "Inorganics 2": "Inorganique 2", "Pilot's Chamber": "Chambre du pilote",
}
ARENAS = {"Colony Hive": "Ruche de la colonie", "Foundry Lair": "Antre de la fonderie", "Derelict Lair": "Antre de l'épave"}
DIFFICULTIES = {"Acid Reign": "Règne de l'acide", "Raging Terror": "Terreur furieuse", "Xenomania": "Xénomanie"}

UI = {
    "Continue": "Continuer", "Continue from mission": "Continuer depuis la mission", "with your saved equipment.": "avec votre équipement sauvegardé.",
    "Return to your current game.": "Retour à la partie en cours.", "Resume Game": "Reprendre", "Start": "Commencer",
    "Choose a difficulty and begin the solo campaign.": "Choisissez une difficulté et lancez la campagne solo.", "Extermination": "Extermination",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "Chassez les xénomorphes avec une escouade de dresseurs sur trois missions de la colonie.",
    "Survival": "Survie", "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "Repoussez les vagues en Survie classique ou affrontez cinq Reines dans « La revanche de la Reine ! ».",
    "Custom Maps": "Cartes perso", "Custom map support is planned for a future update.": "Les cartes perso arriveront dans une prochaine mise à jour.",
    "Online Co-Op": "Coop en ligne", "Online Co-op": "Coop en ligne",
    "Host or join the full campaign or either Survival mode with a friend.": "Jouez la campagne ou un mode Survie avec un ami, en hôte ou en invité.",
    "Load": "Charger", "Choose an end-of-mission save and restore your equipment and progress.": "Choisissez une sauvegarde de fin de mission et retrouvez équipement et progression.",
    "Options": "Options", "Adjust graphics, display, audio, and controls.": "Graphismes, affichage, son et commandes.",
    "Enter Password": "Mot de passe", "Enter an original level password or cheat code.": "Entrez un mot de passe du jeu original ou un code de triche.",
    "Stats": "Statistiques", "Review campaign progress, Survival records, and achievements.": "Progression, records de Survie et succès.",
    "Replays": "Replays", "Watch recorded gameplay and open its screenshots.": "Revoyez vos parties enregistrées et leurs captures.",
    "Exit": "Quitter", "Close Alien Trilogy and return to Windows.": "Fermer Alien Trilogy et revenir à Windows.",
    "F1: Options": "F1 : Options", "Arrow keys: select/change   Enter: confirm   Esc: back": "Flèches : choisir/modifier   Entrée : valider   Échap : retour",
    "Victory": "Victoire", "Campaign missions cleared": "Missions réussies", "Perfect": "Parfait", "Survival runs": "Parties de Survie", "Wins": "Victoires",
    "Survival kills": "Ennemis tués (Survie)", "Deaths": "Morts", "Ammo used": "Munitions utilisées", "Minutes played": "Minutes jouées",
    "Best score": "Meilleur score", "Best waves": "Meilleures vagues", "Achievements": "Succès", "Points": "Points", "Saved replays": "Replays sauvegardés",
    "Continue Extermination - Level": "Continuer l'extermination - niveau", "3: Queen's Lair": "3 : Antre de la Reine", "Play Extermination": "Jouer l'extermination",
    "Load Extermination": "Charger l'extermination", "Back": "Retour", "Continue Extermination": "Continuer l'extermination",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "Nettoyez trois ponts de la colonie, récupérez les plaques d'identité et tuez la Reine.",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "Reprenez au niveau d'extermination atteint (sauvegarde à part, hors histoire et coop).",
    "Play the Extermination level saved in this slot.": "Jouer le niveau d'extermination de cet emplacement.",
    "Save this Extermination level to this slot (you restart it from its beginning).": "Sauvegarder ce niveau ici (il reprendra depuis le début).",
    "Save this Extermination level to one of Extermination's own slots.": "Sauvegarder ce niveau dans un emplacement d'extermination.",
    "Load a level from Extermination's own save slots.": "Charger un niveau depuis les emplacements d'extermination.",
    "Play an Extermination level from one of its three save slots.": "Jouer un niveau depuis l'un des trois emplacements.",
    "Extermination level": "Niveau d'extermination", "saved to slot": "sauvegardé dans l'emplacement",
    "Watch Replay": "Voir le replay", "Screenshots": "Captures", "Older Replay": "Replay précédent", "Newer Replay": "Replay suivant",
    "Unlocked Achievements": "Succès débloqués", "All Achievements": "Tous les succès", "Survival Run History": "Historique de Survie",
    "Previous achievement": "Succès précédent", "Next achievement": "Succès suivant", "No recorded gameplay yet.": "Aucune partie enregistrée.",
    "No achievements unlocked yet.": "Aucun succès débloqué.", "points": "points", "Unlocked": "Débloqué", "Locked": "Verrouillé", "/101 unlocked": "/101 débloqués",
    "No Survival runs recorded.": "Aucune partie de Survie.", "Run History": "Historique", "Previous run": "Partie précédente", "Next run": "Partie suivante",
    "Main menu": "Menu principal", "Play the selected recorded mission or Survival run.": "Lire l'enregistrement choisi.",
    "Open the screenshot folder for this replay.": "Ouvrir le dossier des captures de ce replay.", "Select an older recording.": "Enregistrement précédent.",
    "Select a more recent recording.": "Enregistrement suivant.", "Browse the achievements you have earned.": "Voir vos succès.",
    "Browse the full achievement list and its requirements.": "Voir tous les succès et leurs conditions.",
    "Review kills, accuracy, waves, and score for each recorded run.": "Victimes, précision, vagues et score de chaque partie.",
    "View the previous achievement in this list.": "Succès précédent de la liste.", "View the next achievement in this list.": "Succès suivant de la liste.",
    "View an older Survival run.": "Partie de Survie précédente.", "View a more recent Survival run.": "Partie de Survie suivante.",
    "No screenshots for this replay yet.": "Pas encore de captures pour ce replay.", "Could not open the screenshots folder.": "Impossible d'ouvrir le dossier des captures.",
    "Replay data could not be played.": "Impossible de lire le replay.", "Replay recording stopped": "Enregistrement arrêté",
    "Arena": "Arène", "Xeno Skulls": "Crânes xéno", "Play Classic Survival": "Survie classique", "Play Queen's Revenge!": "La revanche de la Reine !",
    "Scoring Skulls": "Crânes de score", "Fun Skulls": "Crânes délire", "ON": "OUI", "OFF": "NON", "No score": "Sans score",
    "Survive ten waves and defeat the final Queen in the selected arena.": "Survivez à dix vagues et tuez la Reine finale dans l'arène choisie.",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "Ruche de la colonie, Antre de la fonderie ou Antre de l'épave.",
    "Start with all five weapons and defeat five Queens in one wave.": "Commencez avec les cinq armes et tuez cinq Reines en une vague.",
    "Choose modifiers for your next Survival run.": "Modificateurs pour la prochaine partie.", "Increase the challenge for a higher final score.": "Plus de difficulté pour un meilleur score.",
    "Change the rules for fun and disable scoring for the run.": "Changez les règles pour rire ; la partie n'est pas notée.",
    "Enabling any Fun Skull makes the run unscored.": "Avec un crâne délire, la partie n'est pas notée.",
    "Arena map unavailable": "Carte de l'arène indisponible", "White: start\nAmber: elevators": "Blanc : départ\nAmbre : ascenseurs",
    "Missing arena files for": "Fichiers d'arène manquants :", "Classic Survival": "Survie classique", "Queen's Revenge!": "La revanche de la Reine !", "Campaign": "Campagne",
    "Host game": "Héberger", "Host IP": "IP de l'hôte", "Paste invitation code": "Coller le code d'invitation", "Invitation code: pasted": "Code d'invitation : collé",
    "Join game": "Rejoindre", "Difficulty": "Difficulté", "TCP port": "Port TCP", "Mode": "Mode", "Mode: Campaign": "Mode : campagne",
    "Mode: Classic Survival": "Mode : survie classique", "Mode: Queen's Revenge!": "Mode : la revanche de la Reine !", "Start session": "Lancer la session",
    "Copy invitation code": "Copier le code d'invitation", "Leave lobby": "Quitter le salon", "Ready - waiting": "Prêt - en attente", "Ready": "Prêt",
    "Scores": "Scores", "Exit to main menu": "Menu principal", "Return to co-op lobby": "Retour au salon", "Disconnect": "Se déconnecter", "TEAM SCORE": "SCORE D'ÉQUIPE",
    "Open a lobby using the selected mode and arena.": "Ouvrir un salon avec le mode et l'arène choisis.", "Choose the campaign or a Survival mode.": "La campagne ou un mode Survie.",
    "Enter the host's IP address before joining.": "Entrez l'adresse IP de l'hôte avant de rejoindre.",
    "Connect using the host's address, TCP port, and invitation code.": "Se connecter avec l'adresse, le port TCP et le code de l'hôte.",
    "Set the connection port. Both players must use the same port.": "Port de connexion. Les deux joueurs doivent utiliser le même.",
    "Start the selected mode once your teammate is ready.": "Lancer le mode choisi quand votre équipier est prêt.",
    "Copy the session invitation to share with your teammate.": "Copier l'invitation pour votre équipier.",
    "Close your connection and return to the main menu.": "Fermer la connexion et revenir au menu.",
    "You are ready. The host can start the campaign.": "Vous êtes prêt. L'hôte peut lancer.", "Tell the host you are ready to play.": "Indiquer à l'hôte que vous êtes prêt.",
    "View the team's points, kills, and deaths.": "Points, victimes et morts de l'équipe.", "Return to the lobby with your teammate after the campaign.": "Retour au salon après la campagne.",
    "Leave the co-op session and return to the main menu.": "Quitter la coop et revenir au menu.",
    "The host advances after a pass or retries a failed mission.": "L'hôte continue après une réussite ou relance une mission ratée.",
    "Paste the invitation code shared by the host.": "Collez le code envoyé par l'hôte.", "Set the difficulty for the next hosted campaign.": "Difficulté de la prochaine campagne hébergée.",
    "Type the host IPv4 address. Enter to finish.": "Tapez l'adresse IPv4 de l'hôte. Entrée pour finir.", "Type TCP port (1-65535). Enter to finish.": "Tapez le port TCP (1-65535). Entrée pour finir.",
    "Unavailable during co-op": "Indisponible en coop", "Cheats unavailable in co-op": "Triche indisponible en coop", "Cheats are disabled during online co-op.": "La triche est désactivée en coop.",
    "9mm Pistol": "Pistolet 9 mm", "Shotgun": "Fusil à pompe", "Flamethrower": "Lance-flammes", "Pulse Rifle": "Fusil à impulsions", "Smart Gun": "Smartgun",
    "Smartgun": "Smartgun", "Pulse rifle": "Fusil à impulsions", "Pistol": "Pistolet", "9mm automatic": "Automatique 9 mm", "Batteries": "Batteries",
    "Mission": "Mission", "Save Game": "Sauvegarder", "Load Game": "Charger", "Exit Game": "Quitter le jeu", "Selected": "Sélectionnée", "Available": "Disponible",
    "Not available": "Indisponible", "Ammunition": "Munitions", "Clips": "Chargeurs", "Inspect this weapon and equip it if you own it.": "Examiner l'arme et l'équiper si vous l'avez.",
    "Check available batteries and use one on a nearby compatible panel.": "Vérifier les batteries et en utiliser une sur un panneau proche.",
    "Review mission objectives and the map if you have the Auto Mapper.": "Objectifs de mission, et carte si vous avez l'Auto-cartographe.",
    "End the current session and return to the title screen.": "Terminer la partie et revenir à l'écran titre.", "Return to the title screen.": "Retour à l'écran titre.",
    "Open the confirmation to quit Alien Trilogy.": "Quitter Alien Trilogy.", "batteries available": "batteries disponibles", "Weapon not available": "Arme indisponible",
    "You have not collected this weapon.": "Vous n'avez pas encore cette arme.",
    "Retry Mission": "Recommencer la mission", "Quit Game": "Quitter le jeu", "Continue game": "Continuer", "Save game": "Sauvegarder",
    "MISSION ASSESSMENT": "BILAN DE MISSION", "Aliens": "Aliens", "ENTER PASSWORD": "MOT DE PASSE", "LEVEL PASSWORD": "MOT DE PASSE DU NIVEAU",
    "MISSION COMPLETE": "MISSION ACCOMPLIE", "MISSION FAILED": "MISSION ÉCHOUÉE", "Required": "Requis",
    "Continue to the mission result options.": "Passer aux options de fin de mission.", "Reveal the full mission statistics.": "Afficher toutes les statistiques.",
    "Restart the failed mission from its entrance.": "Recommencer la mission depuis le début.", "Proceed to the next mission.": "Passer à la mission suivante.",
    "Choose a slot for your mission progress and equipment.": "Choisissez un emplacement pour la progression et l'équipement.",
    "Progress and carried loot saved.": "Progression et équipement sauvegardés.", "Enter": "Valider",
    "Submit the entered level password or cheat code.": "Valider le mot de passe ou le code saisi.", "CHEATS ACTIVATED": "TRICHE ACTIVÉE", "INVALID PASSWORD": "MOT DE PASSE INCORRECT",
    "Progress not saved": "Progression non sauvegardée", "Continue without saving": "Continuer sans sauvegarder",
    "Your progress is not saved. Quitting before your next save loses this mission.": "Votre progression n'est pas sauvegardée. Si vous quittez avant la prochaine sauvegarde, cette mission est perdue.",
    "Player indestructible: On": "Invincible : oui", "Player indestructible: Off": "Invincible : non", "Unlimited ammunition: On": "Munitions illimitées : oui",
    "Unlimited ammunition: Off": "Munitions illimitées : non", "Gimme weapons": "Toutes les armes", "Starting level": "Niveau de départ", "Player indestructible": "Invincible",
    "Toggle protection from damage.": "Activer ou non la protection contre les dégâts.", "Unlimited ammunition": "Munitions illimitées",
    "Toggle unlimited ammunition.": "Activer ou non les munitions illimitées.", "Grant all weapons.": "Obtenir toutes les armes.",
    "Choose which mission a new campaign starts on.": "Mission de départ d'une nouvelle campagne.", "Manage the cheats unlocked by password.": "Gérer les triches débloquées par mot de passe.",
    "SFX and music": "Effets et musique", "Controls": "Commandes", "Camera Sway": "Balancement de caméra", "Graphics": "Graphismes", "Credits": "Crédits",
    "Language": "Langue", "Cheats": "Triche", "Volume": "Volume", "Difficulty (Locked)": "Difficulté (verrouillée)", "Camera Sway: On": "Balancement : oui",
    "Camera Sway: Off": "Balancement : non", "Choose the language the game is shown in. Language packs go in the languages folder.": "Langue du jeu. Les packs de langue vont dans le dossier « languages ».",
    "Adjust sound effects, music, and headphone audio.": "Effets sonores, musique et son au casque.", "Set keyboard, mouse, and controller inputs.": "Clavier, souris et manette.",
    "Choose the default difficulty for a new campaign.": "Difficulté d'une nouvelle campagne.", "Toggle camera and weapon movement while walking or running.": "Mouvement de la caméra et de l'arme en marchant ou en courant.",
    "Set the display mode, rendering quality, and frame rate.": "Mode d'affichage, qualité et fréquence d'images.",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Crédits d'Alien Trilogy: Remastered et du jeu original.",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "Faites défiler : Alien Trilogy: Remastered, puis le jeu original.",
    "Return to the main menu.": "Retour au menu principal.", "Return to the previous menu.": "Retour au menu précédent.",
    "Difficulty stays locked for the current campaign.": "La difficulté reste fixée pour cette campagne.", "Difficulty is locked for this campaign.": "La difficulté de cette campagne est verrouillée.",
    "selected for the next mission": "choisie pour la prochaine mission", "Select the easiest campaign difficulty.": "Difficulté la plus facile.",
    "Select the standard campaign difficulty.": "Difficulté normale.", "Select the hardest campaign difficulty.": "Difficulté la plus dure.",
    "Save anywhere: On": "Sauvegarde libre : oui", "Save anywhere: Off": "Sauvegarde libre : non", "Save anywhere": "Sauvegarde libre",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "Sauvegardez et chargez la campagne à tout moment depuis le menu pause (F5 sauvegarde, F8 charge). « Non » garde la sauvegarde d'origine.",
    "Save State": "Sauvegarder l'état", "Load State": "Charger l'état", "Save the game exactly as it is now.": "Sauvegarder le jeu tel quel.",
    "Return to a moment you saved.": "Revenir à un moment sauvegardé.", "Save the game exactly as it is now to this slot.": "Sauvegarder le jeu tel quel dans cet emplacement.",
    "Return to the moment saved in this slot.": "Revenir au moment de cet emplacement.", "Save anywhere is off (Options)": "Sauvegarde libre désactivée (Options)",
    "Save states are for the solo campaign only": "Réservé à la campagne solo", "Cannot save now": "Impossible de sauvegarder maintenant",
    "Cannot save while dead": "Impossible de sauvegarder mort", "Cannot save with a facehugger attached": "Impossible de sauvegarder avec un facehugger sur le visage",
    "This slot has no save state": "Cet emplacement est vide", "This save state is from another version of the game": "Sauvegarde d'une autre version du jeu",
    "This save state is damaged": "Sauvegarde endommagée", "This file is not a save state": "Ce fichier n'est pas une sauvegarde",
    "The saved mission is not installed": "La mission sauvegardée est introuvable", "This save state is from a different map": "Sauvegarde d'une autre carte",
    "Fire": "Tirer", "Grenade / secondary fire": "Grenade / tir secondaire", "Use": "Utiliser", "Next weapon": "Arme suivante", "Previous weapon": "Arme précédente",
    "Sprint": "Sprinter", "Objectives": "Objectifs", "Auto mapper": "Auto-cartographe", "Auto Mapper": "Auto-cartographe", "Pause": "Pause", "Forward": "Avancer",
    "Backward": "Reculer", "Strafe left": "Pas à gauche", "Strafe right": "Pas à droite", "Restart": "Recommencer", "Left mouse": "Clic gauche", "Right mouse": "Clic droit",
    "Middle mouse": "Clic molette", "Mouse sensitivity": "Sensibilité de la souris", "Invert mouse: On": "Souris inversée : oui", "Invert mouse: Off": "Souris inversée : non",
    "Invert mouse": "Souris inversée", "Restore defaults": "Par défaut", "Controller settings": "Réglages manette",
    "Choose a new keyboard or mouse input for this action.": "Choisissez une touche ou un bouton de souris pour cette action.",
    "Press a key or mouse button. Esc cancels.": "Appuyez sur une touche ou un bouton. Échap annule.",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "Vitesse de rotation de la caméra à la souris. Descendez sous 1.0 pour les souris à haute résolution (DPI).", "Reverse vertical mouse look.": "Inverser l'axe vertical de la souris.",
    "Reset the controls to their default settings.": "Rétablir les commandes par défaut.", "Adjust controller aim, vibration, and button bindings.": "Visée, vibration et boutons de la manette.",
    "Controller: On": "Manette : oui", "Controller: Off": "Manette : non", "Horizontal sensitivity": "Sensibilité horizontale", "Vertical sensitivity": "Sensibilité verticale",
    "Invert look: On": "Vue inversée : oui", "Invert look: Off": "Vue inversée : non", "Stick deadzone": "Zone morte du stick", "Vibration": "Vibration", "Vibration: Off": "Vibration : non",
    "Remap buttons": "Assigner les boutons", "Test vibration": "Tester la vibration", "Restore controller defaults": "Manette par défaut", "Restore default layout": "Disposition par défaut",
    "No controller connected": "Aucune manette", "Controller": "Manette", "Enable or disable controller input.": "Activer ou non la manette.",
    "Adjust how fast the right stick turns the camera.": "Vitesse de rotation au stick droit.", "Adjust how fast the right stick looks up and down.": "Vitesse verticale au stick droit.",
    "Invert look": "Vue inversée", "Reverse vertical camera movement on the right stick.": "Inverser l'axe vertical du stick droit.",
    "Set how far a stick must move before it responds.": "Course du stick avant qu'il ne réagisse.", "Adjust controller rumble strength.": "Force de la vibration.",
    "Choose a controller input for each action.": "Un bouton pour chaque action.", "Play a short rumble on the connected controller.": "Courte vibration de la manette.",
    "Reset controller settings and bindings.": "Rétablir réglages et boutons de la manette.", "Reset controller bindings to the default layout.": "Rétablir la disposition par défaut.",
    "Assign a different controller input to this action.": "Assigner un autre bouton à cette action.", "Shows the currently detected controller.": "Manette détectée.",
    "Testing vibration": "Test de vibration", "Vibration is off": "Vibration désactivée", "Press a button/trigger.": "Appuyez sur un bouton ou une gâchette.",
    "or Esc cancels.": "ou Échap pour annuler.", "Default layout restored": "Disposition par défaut rétablie", "Navigate": "Naviguer", "Choose": "Choisir", "Assign": "Assigner",
    "Button assigned": "Bouton assigné", "Select": "Choisir", "Confirm": "Valider", "Use / select": "Utiliser / choisir", "Resume": "Reprendre",
    "Controller disconnected": "Manette déconnectée", "Vibration is unavailable on this controller connection": "Vibration indisponible avec cette connexion",
    "Hit vibration: Off": "Vibration aux impacts : non", "Hit vibration: Light": "Vibration aux impacts : légère", "Hit vibration: Strong": "Vibration aux impacts : forte",
    "Hit vibration": "Vibration aux impacts", "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.": "Vibration quand vous êtes touché : « forte » suit les dégâts, « légère » est une courte impulsion.",
    "Left stick": "Stick gauche", "Right stick": "Stick droit", "D-pad up": "Croix haut", "D-pad down": "Croix bas", "D-pad left": "Croix gauche", "D-pad right": "Croix droite",
    "Sound Effects": "Effets sonores", "Disc Music": "Musique du CD", "Spatial audio: Headphones": "Son spatial : casque", "Spatial audio: Stereo": "Son spatial : stéréo",
    "Spatial audio": "Son spatial", "Adjust the volume of effects, weapons, and menu sounds.": "Volume des effets, des armes et du menu.",
    "Adjust the volume of the original soundtrack.": "Volume de la bande-son originale.", "Switch between headphone spatial audio and stereo.": "Son spatial au casque ou stéréo.",
    "Audio device could not start": "Impossible de démarrer le périphérique audio",
    "Display: Windowed": "Affichage : fenêtré", "Display: Borderless fullscreen": "Affichage : plein écran sans bordure", "Display: Fullscreen": "Affichage : plein écran",
    "Resolution": "Résolution", "Rendering: Full resolution": "Rendu : pleine résolution", "Rendering: Performance": "Rendu : performances", "Graphics API": "API graphique",
    "Software": "Logiciel", "Field of view": "Champ de vision", "degrees": "degrés", "Aspect ratio": "Format d'image", "Frame rate": "Images par seconde",
    "Frame rate: Unlimited": "Images par seconde : illimité", "Vertical sync: On": "Synchro verticale : oui", "Vertical sync: Off": "Synchro verticale : non",
    "Antialiasing: Off (GPU only)": "Anticrénelage : non (GPU seulement)", "Antialiasing": "Anticrénelage", "Antialiasing: Off": "Anticrénelage : non", "Monitor": "Écran",
    "Primary display": "Écran principal", "Texture filtering: Nearest (software)": "Filtrage : aucun (logiciel)", "Texture filtering: Bilinear": "Filtrage : bilinéaire",
    "Texture filtering: Nearest (original)": "Filtrage : aucun (original)", "Performance display: On (F10)": "Affichage des performances : oui (F10)",
    "Performance display: Off (F10)": "Affichage des performances : non (F10)", "Crosshair: Off": "Réticule : non", "Crosshair: Static": "Réticule : fixe",
    "HD textures: On": "Textures HD : oui", "HD textures: Off": "Textures HD : non", "HD textures": "Textures HD", "HD Texture Pack": "Pack de textures HD",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "Utilise le pack de textures HD d'ElectronicRave, placé dans le dossier « textures ». Rendu GPU requis. « Non » garde les textures d'origine.",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "Les textures HD nécessitent DirectX 11, DirectX 12 ou Vulkan",
    "Free look: On": "Vue libre : oui", "Free look: Off": "Vue libre : non", "Free look": "Vue libre", "Look (hold)": "Regarder (maintenir)",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "Regardez en haut et en bas avec la souris ou le stick droit. « Non » est l'original : maintenez « Regarder » et utilisez Avancer/Reculer.",
    "CRT filter: Off": "Filtre CRT : non",
    "CRT filter: Game": "Filtre CRT : jeu",
    "CRT filter: Map": "Filtre CRT : carte",
    "CRT filter: Both": "Filtre CRT : les deux",
    "CRT filter": "Filtre CRT",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "Lignes de balayage et bords adoucis d'un tube sur le jeu, la carte ou les deux, comme une vieille télé.",
    "Draw distance: Original": "Distance d'affichage : originale",
    "Draw distance: Far": "Distance d'affichage : loin",
    "Draw distance: Farther": "Distance d'affichage : plus loin",
    "Draw distance: Farthest": "Distance d'affichage : maximale",
    "Draw distance": "Distance d'affichage",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "Jusqu'où les niveaux restent éclairés avant de se fondre dans le noir. « Originale » est le court fondu du jeu d'origine.",
    "Always run: On": "Toujours courir : oui",
    "Always run: Off": "Toujours courir : non",
    "Always run": "Toujours courir",
    "Run without holding Sprint. Holding Sprint then walks instead.": "Courir sans maintenir « Sprinter ». Le maintenir fait alors marcher.",
    "Enemy flinching: Original": "Recul des ennemis : original",
    "Enemy flinching: Reduced": "Recul des ennemis : réduit",
    "Enemy flinching": "Recul des ennemis",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "« Réduit » : les ennemis reculent sur un tir sur quatre au lieu de chaque tir, un tir continu ne peut plus les paralyser. Les dégâts ne changent pas.",
    "Mouse 4": "Souris 4",
    "Mouse 5": "Souris 5",
    "Wheel up": "Molette haut",
    "Wheel down": "Molette bas",
    "Restart Mission": "Recommencer la mission",
    "Start this mission again from its entrance, with the equipment you brought into it.": "Recommencer cette mission depuis le début, avec l'équipement que vous aviez en y entrant.",
    "Scroll the briefing with Up/Down or the mouse wheel.": "Faites défiler le briefing avec Haut/Bas ou la molette de la souris.",
    "Record replays: On": "Enregistrer les replays : oui",
    "Record replays: Off": "Enregistrer les replays : non",
    "Record replays": "Enregistrer les replays",
    "Delete Replay": "Supprimer le replay",
    "Delete All Replays": "Supprimer tous les replays",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "Enregistre chaque mission et partie de Survie pour les revoir depuis cette page. « Non » économise de l'espace disque.",
    "Delete this replay for good. Its screenshots are kept.": "Supprimer définitivement ce replay. Ses captures d'écran sont conservées.",
    "Keep this replay.": "Garder ce replay.",
    "Delete every replay for good. Screenshots are kept.": "Supprimer définitivement tous les replays. Les captures d'écran sont conservées.",
    "Keep your replays.": "Garder vos replays.",
    "Replay deleted": "Replay supprimé",
    "All replays deleted": "Tous les replays ont été supprimés",
    "The replay could not be deleted": "Impossible de supprimer le replay",
    "Weapon switch: Original": "Changement d'arme : original",
    "Weapon switch: Fast": "Changement d'arme : rapide",
    "Weapon switch": "Changement d'arme",
    "Level fades: On": "Fondus de niveau : oui",
    "Level fades: Off": "Fondus de niveau : non",
    "Level fades": "Fondus de niveau",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "« Original » abaisse l'arme hors de vue et lève la suivante, comme l'original. « Rapide » change aussitôt.",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "Fondu à l'arrivée dans un niveau, et demi-tour dans l'ascenseur pendant le fondu de sortie. « Non » charge aussitôt.",
    "Brightness": "Luminosité", "# (original)": "# (d'origine)",
    "Contrast": "Contraste",
    "Gamma": "Gamma",
    "Highlights": "Hautes lumières",
    "Midtones": "Tons moyens",
    "Shadows": "Ombres",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "Accentue ou adoucit l'écart entre le sombre et le clair. 0 correspond à l'original.",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "Éclaircit ou assombrit le milieu de la gamme sans toucher au noir ni au blanc. 0 correspond à l'original.",
    "Brighten or dim the lightest parts. 0 is the original.": "Éclaircit ou atténue les parties les plus claires. 0 correspond à l'original.",
    "Brighten or dim the middle shades. 0 is the original.": "Éclaircit ou atténue les tons moyens. 0 correspond à l'original.",
    "Lift or deepen the darkest parts. 0 is the original.": "Éclaircit ou assombrit les parties les plus sombres. 0 correspond à l'original.",
    "Keep these settings and return to Graphics.": "Garde ces réglages et revient à Graphismes.",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "Luminosité, contraste, gamma, hautes lumières, tons moyens et ombres, avec le jeu affiché en direct pendant le réglage.",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "Rend les niveaux plus clairs ou plus sombres. 5 correspond à l'original ; l'interface ne change pas.",
    "Reload": "Recharger",
    "Crosshair: Reactive": "Réticule : dynamique", "Crosshair": "Réticule", "Damage flash: On": "Flash de dégâts : oui", "Damage flash: Off": "Flash de dégâts : non",
    "Damage flash": "Flash de dégâts", "Flash the edges of the screen red when you are hurt. Off keeps the original look.": "Les bords de l'écran rougissent quand vous êtes touché. « Non » garde l'aspect d'origine.",
    "Display": "Affichage", "Switch between windowed, borderless fullscreen, and fullscreen.": "Fenêtré, plein écran sans bordure ou plein écran.",
    "Choose the game's display resolution.": "Résolution d'affichage du jeu.", "Rendering": "Rendu",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "Pleine résolution, ou rendu allégé en mode performances.",
    "Choose a renderer. Restart the game to apply the change.": "Choisissez un moteur de rendu. Effectif après redémarrage.",
    "Adjust how much of the world is visible. HUD size stays the same.": "Étendue du monde visible. L'interface garde sa taille.", "Choose the shape of the gameplay area.": "Format de la zone de jeu.",
    "Set a maximum frame rate or allow unlimited FPS.": "Limite d'images par seconde, ou illimité.", "Vertical sync": "Synchro verticale",
    "Sync presentation to the monitor to reduce tearing.": "Synchroniser avec l'écran pour éviter les déchirures.", "Smooth geometry edges with MSAA on a GPU renderer.": "Lisser les contours avec le MSAA (GPU).",
    "Choose which monitor displays the game.": "Écran utilisé pour le jeu.", "Texture filtering": "Filtrage des textures",
    "Choose sharp original pixels or smoother bilinear textures.": "Pixels nets d'origine ou textures lissées.", "Performance display": "Affichage des performances",
    "Show or hide FPS and frame time. You can also press F10.": "Afficher les images par seconde. Aussi avec F10.",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "Dynamique : un réticule par arme, qui s'ouvre au tir et en mouvement et rougit sur une cible.",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "Le filtrage bilinéaire exige DirectX 11, DirectX 12 ou Vulkan",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "Le MSAA exige DirectX 11, DirectX 12 ou Vulkan", "Restart the game to apply the graphics API.": "Redémarrez le jeu pour changer d'API graphique.",
    "Display mode unavailable. Using borderless fullscreen.": "Mode indisponible. Plein écran sans bordure utilisé.", "Auto": "Auto",
    "No": "Non", "Yes": "Oui", "Slot": "Emplacement", "- Empty": "- vide", "- Level": "- niveau", "Empty": "Vide", "This slot is empty.": "Cet emplacement est vide.",
    "No valid progress save is available.": "Aucune sauvegarde valide.", "Could not save to this slot.": "Sauvegarde impossible ici.",
    "Load campaign progress and equipment from this slot.": "Charger progression et équipement depuis cet emplacement.",
    "Save the next mission and your carried equipment to this slot.": "Sauvegarder la prochaine mission et l'équipement ici.",
    "Replace the current mission and choose a difficulty for a new campaign.": "Abandonner la partie et choisir la difficulté d'une nouvelle campagne.",
    "Keep your current campaign.": "Garder la campagne en cours.", "Restart this mission from its entrance.": "Recommencer cette mission depuis le début.",
    "Keep playing from your current position.": "Continuer depuis votre position.", "Close the game. Progress since your last save will be lost.": "Fermer le jeu. La progression depuis la dernière sauvegarde sera perdue.",
    "Cancel and return to the previous screen.": "Annuler et revenir.", "Close the map and return to the game.": "Fermer la carte et revenir au jeu.",
    "Eggs": "Œufs", "Facehuggers": "Facehuggers", "Chestbursters": "Chestbursters", "Bambi aliens": "Aliens bambi", "Warriors": "Guerriers", "Queen": "Reine",
    "Ceiling aliens": "Aliens au plafond", "Colonists": "Colons", "Guards": "Gardes", "Soldiers": "Soldats", "Synthetics": "Synthétiques", "Handlers": "Dresseurs",
    "Explosive barrels": "Barils explosifs", "Crates": "Caisses", "Reinforced barricades": "Barricades renforcées", "Control panels": "Panneaux de contrôle",
    "Doors unlocked": "Portes ouvertes", "Lifts activated": "Ascenseurs activés", "ID tags": "Plaques d'identité", "Objective type": "Type d'objectif",
    "Complete the mission objectives and reach the extraction point.": "Remplissez les objectifs et rejoignez le point d'extraction.",
    "Mission objectives incomplete — press B": "Objectifs incomplets – appuyez sur B", "Extraction complete": "Extraction terminée",
    "Seismic charges": "Charges sismiques", "Battery": "Batterie", "Night vision goggles": "Lunettes de vision nocturne", "9mm ammunition clip": "Chargeur 9 mm",
    "Shotgun cartridges": "Cartouches", "Pulse rifle clip": "Chargeur de fusil à impulsions", "Grenades": "Grenades", "Flamethrower fuel": "Carburant de lance-flammes",
    "Flamethower fuel": "Carburant de lance-flammes", "Smartgun ammunition": "Munitions de smartgun", "Identity tag": "Plaque d'identité", "Hypo pack": "Kit hypo",
    "Hypo Pack": "Kit hypo", "Acid vest": "Gilet anti-acide", "Body suit": "Combinaison", "Medikit": "Médikit", "MediKit": "Médikit", "DermPatch": "Patch dermique",
    "Boots": "Bottes", "Protective boots": "Bottes de protection", "Adrenaline": "Adrénaline", "Adreneline burst": "Poussée d'adrénaline", "Shoulder lamp": "Lampe d'épaule",
    "Shoulder Lamp": "Lampe d'épaule", "Night Vision": "Vision nocturne", "Item": "Objet", "none": "aucun",
    "Steam valve closed": "Valve de vapeur fermée", "Flame jet shut down": "Jet de flammes coupé", "Invalid level action": "Action impossible",
    "Power or another switch is required": "Il faut du courant ou un autre interrupteur", "Battery required": "Batterie requise", "Panel already activated": "Panneau déjà activé",
    "Lift requires another switch": "L'ascenseur exige un autre interrupteur", "This level mechanism is not integrated yet": "Ce mécanisme ne fonctionne pas encore",
    "No action linked to this panel": "Ce panneau ne commande rien", "Panel activated": "Panneau activé", "Panel inactive": "Panneau inactif", "Door activated": "Porte ouverte",
    "Door powered up": "Porte alimentée", "Door locked": "Porte verrouillée", "Lift activated": "Ascenseur activé",
    "Activate the linked power or battery panel": "Activez le panneau d'alimentation ou de batterie lié", "Shoulder lamp recharged.": "Lampe d'épaule rechargée.",
    "No shoulder lamp collected.": "Vous n'avez pas de lampe d'épaule.", "Auto Mapper not collected in this level": "Pas d'auto-cartographe dans ce niveau",
    "No ammo available": "Plus de munitions", "rounds available": "coups", "No pulse rifle grenades": "Plus de grenades de fusil à impulsions",
    "No seismic charges": "Plus de charges sismiques", "Lethal surface": "Sol mortel", "Molten surface damage": "Dégâts de métal en fusion",
    "Corrosive surface damage": "Dégâts d'acide", "Restarted": "Recommencé", "Resumed gameplay": "Partie reprise", "Achievement unlocked": "Succès débloqué",
    "ALARM": "ALARME", "Enter: mission assessment": "Entrée : bilan de mission", "Mission brief": "Briefing", "Incoming data transfer ...": "Réception des données ...",
    "Reveal briefing": "Afficher le briefing", "Hit Enter to Continue...": "Appuyez sur Entrée pour continuer...", "Loading data": "Chargement", "Game Over": "Partie terminée",
    "Health": "Santé", "Armor": "Armure", "RELOADING": "RECHARGEMENT", "Live enemies": "Ennemis vivants",
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "DEUX REINES ABATTUES - RAVITAILLEMENT LARGUÉ", "THE QUEEN DESCENDS FROM HER THRONE.": "LA REINE DESCEND DE SON TRÔNE.",
    "THE QUEEN IS AGITATED.": "LA REINE S'AGITE.", "THE QUEEN IS LIVID.": "LA REINE EST FURIEUSE.", "THE QUEEN IS NOT PLEASED.": "LA REINE N'EST PAS CONTENTE.",
    "Overrun": "Submergé", "Could not save Survival run history.": "Impossible d'enregistrer l'historique de Survie.", "LAST LIFE": "DERNIÈRE VIE",
    "QUEEN'S REVENGE!": "LA REVANCHE DE LA REINE !", "LEVEL CLEARED": "NIVEAU NETTOYÉ", "ALL FIVE QUEENS DEFEATED": "LES CINQ REINES SONT MORTES",
    "EVERY WAVE SURVIVED": "TOUTES LES VAGUES SURVÉCUES", "THE QUEEN IS DEAD": "LA REINE EST MORTE", "(UNSCORED)": "(SANS SCORE)", "Score": "Score",
    "Kills": "Victimes", "Time": "Temps", "Accuracy": "Précision",
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "Une fois les Chambres des œufs nettoyées – chaque alien, chaque plaque –, l'ascenseur de sortie descend l'escouade dans l'Antre de la Reine. Un smartgun vous y attend. Tuez la Reine.",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "ANTRE DE LA REINE - PRENEZ LE SMARTGUN ET FAITES FEU", "CREW ARCHIVES": "ARCHIVES DE L'ÉQUIPAGE",
    "QUARANTINE LOCKERS": "CASIERS DE QUARANTAINE", "RELAY CONTROL": "CONTRÔLE DES RELAIS", "COOLANT MONITORING": "SURVEILLANCE DU REFROIDISSEMENT",
    "DEPARTURE LOUNGE": "SALLE D'EMBARQUEMENT", "SHUTTLE SECURITY": "SÉCURITÉ DE LA NAVETTE", "RECOVER ALL ID TAGS FIRST": "RÉCUPÉREZ D'ABORD TOUTES LES PLAQUES",
    "CLEAR THE DECK FIRST": "NETTOYEZ D'ABORD LE PONT", "DEFEAT THE QUEEN BEFORE BOARDING": "TUEZ LA REINE AVANT D'EMBARQUER", "CREW ID TAG RECOVERED": "PLAQUE RÉCUPÉRÉE",
    "RECOVER THIS AREA'S ID TAGS FIRST": "RÉCUPÉREZ D'ABORD LES PLAQUES DE LA ZONE", "CLEAR THIS AREA FIRST": "NETTOYEZ D'ABORD CETTE ZONE",
    "REVIVING HANDLER": "RÉANIMATION DU DRESSEUR", "HANDLER": "DRESSEUR", "IS BACK ON THEIR FEET": "EST DE NOUVEAU DEBOUT", "- ACCESS GRANTED": "- ACCÈS AUTORISÉ",
    "ACCESS GRANTED": "ACCÈS AUTORISÉ", "THE QUEEN IS DEAD - EXTRACTION INBOUND": "LA REINE EST MORTE - EXTRACTION EN APPROCHE",
    "EXTERMINATION COMPLETE - SHUTTLE AWAY": "EXTERMINATION TERMINÉE - DÉCOLLAGE", "KILL THE QUEEN": "TUEZ LA REINE",
    "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "PRENEZ LE SMARTGUN - PUIS TUEZ LA REINE", "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "PONT NETTOYÉ - ASCENSEUR VERS L'ANTRE DE LA REINE",
    "DECK CLEAR - TO THE EXIT ELEVATOR": "PONT NETTOYÉ - VERS L'ASCENSEUR", "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "PLAQUES DE LA ZONE RÉCUPÉRÉES - VERS L'ASCENSEUR",
    "(THIS AREA)": "(CETTE ZONE)", "FACE THE ELEVATOR WALL, USE: BACK TO": "FACE AU MUR DE L'ASCENSEUR, UTILISER : RETOUR À", "USE: OPEN": "UTILISER : OUVRIR",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "PLAQUE À L'INTÉRIEUR : TIREZ DANS LA CAISSE", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "PLAQUE À L'INTÉRIEUR : TIREZ DANS LE CASIER",
    "USE: SEARCH BOX": "UTILISER : FOUILLER LA BOÎTE", "USE: SEARCH LOCKER": "UTILISER : FOUILLER LE CASIER", "USE: TAKE TAG": "UTILISER : PRENDRE LA PLAQUE",
    "DOWN - HOLD USE TO REVIVE": "À TERRE - MAINTENEZ UTILISER POUR RÉANIMER", "DEFEAT THE QUEEN": "TUEZ LA REINE",
    "Photo mode": "Mode photo", "PHOTO MODE - Press H to hide guides, Enter to capture": "MODE PHOTO - H masque les repères, Entrée prend la photo", "Photo saved": "Photo enregistrée",
    "Could not save screenshot": "Impossible d'enregistrer la capture", "- Paused (click to capture mouse)": "- En pause (cliquez pour capturer la souris)",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "REPLAY EN PAUSE   Espace : reprendre   P : mode photo   Échap : quitter",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "REPLAY   Espace : pause   P : mode photo   Échap : quitter",
    "Roll": "Roulis", "Speed": "Vitesse", "Filter": "Filtre", "Torch": "Lampe", "Grid": "Grille", "Off": "Non", "Thirds": "Tiers", "Depth of field": "Profondeur de champ",
    "Depth of field: Off": "Profondeur de champ : non", "Focus: centre of frame": "Mise au point : centre", "Capture": "Photo", "Camera Speed": "Vitesse caméra",
    "Grid: Off": "Grille : non", "Grid: Rule of Thirds": "Grille : règle des tiers", "Grid: Crosshair & Frame": "Grille : croix et cadre", "Studio Fill Light: ON": "Éclairage d'appoint : OUI",
    "Studio Fill Light: OFF": "Éclairage d'appoint : NON", "Camera Roll Reset": "Roulis réinitialisé", "Reset roll": "Réinitialiser le roulis", "Normal": "Normal",
    "Noir (B&W)": "Noir (N&B)", "Motion Tracker (Phosphor)": "Détecteur de mouvement (phosphore)", "Surveillance (CCTV)": "Surveillance (caméra)", "Hive Amber": "Ambre de ruche",
    "Sepia": "Sépia", "Predator Tint": "Teinte Predator", "Noir": "Noir", "Phosphor": "Phosphore", "CCTV": "Caméra", "Sticks Fly / Look": "Sticks : vol / regard", "Down / Up": "Bas / haut",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD vol   Espace/C haut/bas   Z/X roulis   R réinit.   [ ] zoom",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F filtre   G grille   L lampe   . image   , / profondeur   Alt curseur souris",
    "H Hide UI   Enter Capture   Esc Exit": "H masquer   Entrée photo   Échap quitter",
    "Acid Skull": "Crâne de l'acide", "Crippled Skull": "Crâne de l'éclopé", "Broken Visor Skull": "Crâne de la visière brisée", "Gun Malfunction Skull": "Crâne de l'enrayage",
    "Exoskeleton Upgrade Skull": "Crâne de l'exosquelette", "Trigger Finger Skull": "Crâne de la gâchette facile", "Electric Boots Skull": "Crâne des bottes électriques",
    "Infinite Ammo Skull": "Crâne des munitions infinies", "Honey, I Shrunk The Kids Skull": "Crâne « Chérie, j'ai rétréci les gosses »", "Rocket Man Skull": "Crâne de l'homme-fusée",
    "Last Stand Skull": "Crâne du dernier carré", "No Resupply Skull": "Crâne sans ravitaillement", "Swarm Skull": "Crâne de l'essaim", "Chain Reaction Skull": "Crâne de la réaction en chaîne",
    "Facehugger Party Skull": "Crâne de la fête aux facehuggers", "Lucky Dip Skull": "Crâne de la pochette surprise", "Game Over, Man! Skull": "Crâne « Game over, mec ! »",
    "Enemy acid deals twice the damage.": "L'acide ennemi fait double dégâts.", "Walk and sprint 25% slower.": "Marche et sprint 25 % plus lents.",
    "Hides the gameplay HUD.": "Masque l'interface de jeu.", "Firing uses twice the normal ammo.": "Tirer consomme deux fois plus de munitions.",
    "Xenos, the Queen, synths and humans have 25% more health.": "Xénos, Reine, synthétiques et humains ont 25 % de santé en plus.",
    "Fire twice as fast.": "Tir deux fois plus rapide.", "Walk and sprint twice as fast.": "Marche et sprint deux fois plus rapides.",
    "Infinite ammo, charges and grenades.": "Munitions, charges et grenades infinies.",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "Certains ennemis paraissent deux fois plus petits ou plus grands. Les zones de touche restent les mêmes.",
    "Every gun fires grenades using its own ammo.": "Chaque arme tire des grenades avec ses propres munitions.", "You have one life for the entire run.": "Une seule vie pour toute la partie.",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "Les caches sont pleines au départ et ne se remplissent jamais. Les ennemis lâchent toujours du butin.",
    "25% more Xenos per wave. The active enemy limit stays the same.": "25 % de xénos en plus par vague. Le nombre maximal d'ennemis actifs ne change pas.",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "Barils et grenades ont 50 % de chances de déclencher une seconde explosion.",
    "Some Xenos are replaced by facehuggers each wave.": "À chaque vague, des xénos sont remplacés par des facehuggers.",
    "Each wave equips a random weapon you own and gives you ammo for it.": "Chaque vague vous équipe d'une de vos armes au hasard, avec ses munitions.",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "Les ennemis font double dégâts. Score x20 avec le crâne de l'exosquelette.",
    "Hicks would approve...": "Hicks approuverait...", "Relight my Fire...": "Rallume mon feu...", "10x24mm caseless action.": "10x24 mm sans douille.", "Time for Payback!": "L'heure de la revanche !",
    "This thing is crap!": "Ce truc est nul !", "Eat that!": "Prends ça !", "Let it burn!": "Que ça brûle !", "Colonial Marines' finest!": "La crème des Colonial Marines !",
    "There's nothing left of 'em!": "Il n'en reste plus rien !", "Nothing can phase me!": "Rien ne m'arrête !", "Tough as old boots!": "Coriace comme une vieille botte !",
    "I'll never get that time back...": "Ce temps-là ne reviendra jamais...", "Red... or white gloop mist": "Brume rouge... ou blanche", "Green mush everywhere!": "De la bouillie verte partout !",
    "Well done you.": "Bravo à toi.", "Hold the line!": "Tenez la ligne !", "Hive cleaned out.": "Ruche nettoyée.", "Into the furnace.": "Dans la fournaise.", "Forged in acid.": "Forgé dans l'acide.",
    "Nobody home...": "Personne à la maison...", "Scrap the lot of 'em!": "Tous à la ferraille !", "Not a scratch.": "Pas une égratignure.", "Tour of duty.": "Service accompli.",
    "Skull and bones.": "Crânes et os.", "Last Marine standing.": "Le dernier Marine debout.", "Better together.": "Mieux à deux.", "Bug stomper.": "Écraseur d'insectes.",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "Trouvez le fusil à pompe : section 1, niveau 1 (Entrée)",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "Trouvez le lance-flammes : section 1, niveau 2 (Complexe extérieur)",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "Trouvez le fusil à impulsions : section 1, niveau 4 (Labo médical)",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "Trouvez le smartgun : section 2, niveau 4 (Fonderie de plomb)",
    "Kill 50 enemies with the Pistol (resets upon death)": "Tuez 50 ennemis au pistolet (remis à zéro à la mort)",
    "Kill 100 enemies with the Shotgun (resets upon death)": "Tuez 100 ennemis au fusil à pompe (remis à zéro à la mort)",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "Tuez 75 ennemis au lance-flammes (remis à zéro à la mort)",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "Tuez 200 ennemis au fusil à impulsions (remis à zéro à la mort)",
    "Kill 150 enemies with the Smartgun (resets upon death)": "Tuez 150 ennemis au smartgun (remis à zéro à la mort)",
    "Reach 400 health or more": "Atteignez 400 de santé ou plus", "Reach 200 armour": "Atteignez 200 d'armure",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "Tuez 10 guerriers xénomorphes au pistolet (remis à zéro à la mort)",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "Tuez 15 soldats, synthétiques ou dresseurs de la Compagnie au fusil à pompe (remis à zéro à la mort)",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "Tuez 30 facehuggers ou chestbursters au smartgun (remis à zéro à la mort)",
    "Finish off an Alien Queen using the Pistol": "Achevez une Reine alien au pistolet",
    "Survive 5 waves in the Colony Hive": "Survivez à 5 vagues dans la Ruche de la colonie", "Win the Colony Hive: all 10 waves and the Queen": "Gagnez dans la Ruche de la colonie : 10 vagues et la Reine",
    "Survive 5 waves in the Foundry Lair": "Survivez à 5 vagues dans l'Antre de la fonderie", "Win the Foundry Lair: all 10 waves and the Queen": "Gagnez dans l'Antre de la fonderie : 10 vagues et la Reine",
    "Survive 5 waves in the Derelict Lair": "Survivez à 5 vagues dans l'Antre de l'épave", "Win the Derelict Lair: all 10 waves and the Queen": "Gagnez dans l'Antre de l'épave : 10 vagues et la Reine",
    "Win a Survival arena without losing a life": "Gagnez une arène sans perdre de vie", "Win all three Survival arenas": "Gagnez les trois arènes",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "Gagnez une arène avec au moins 3 crânes de score",
    "Win a Survival arena with the Last Stand Skull on": "Gagnez une arène avec le crâne du dernier carré",
    "Win a Survival arena in online co-op (not yet available)": "Gagnez une arène en coop en ligne (pas encore disponible)", "Kill 250 enemies in one Survival run": "Tuez 250 ennemis en une partie de Survie",
    "Start game": "Commencer", "Load game": "Charger", "Display credits": "Crédits", "Camera sway": "Balancement de caméra", "Enter password": "Mot de passe",
    "Controller options": "Options de la manette", "Music volume": "Volume de la musique", "Sound effects volume": "Volume des effets", "Video Mode": "Mode vidéo",
    "Secrets:": "Secrets :", "Mission:": "Mission :", "Aliens:": "Aliens :", "Game Saved": "Partie sauvegardée", "SELECT CONTROL METHOD": "CHOISISSEZ LES COMMANDES",
    "EXIT GAME": "QUITTER LE JEU", "CDDA VOLUME": "VOLUME MUSIQUE", "SFX VOLUME": "VOLUME EFFETS", "ARE YOU SURE ?": "ÊTES-VOUS SÛR ?", "* Loading data *": "* Chargement *",
    "Music": "Musique", "SFX": "Effets", "Quit": "Quitter", "Accept": "Accepter", "Delete": "Supprimer", "NO": "NON", "YES": "OUI", "None": "Aucun",
}
COUNTED = {
    "NEXT WAVE IN #": "PROCHAINE VAGUE DANS #", "WAVE #/#": "VAGUE #/#", "ENEMIES #": "ENNEMIS #", "LIVES #": "VIES #", "SCORE #": "SCORE #",
    "# WAVES, # LIVES": "# VAGUES, # VIES", "# LIVES LEFT": "ENCORE # VIES", "XENOS LEFT #": "XÉNOS RESTANTS : #", "CREW ID TAGS # / #": "PLAQUES D'ÉQUIPAGE # / #",
    "Section # Level #": "Section # niveau #", "Section # - Level #": "Section # - niveau #", "Section # Supply Drop #": "Section #, ravitaillement #",
    "# batteries available": "# batteries disponibles", "Batteries #": "Batteries #", "Kills #": "Victimes #", "# Available": "# disponibles", "Ammunition #": "Munitions #",
    "Ammunition #   Clips #": "Munitions #   Chargeurs #", "#/# unlocked": "#/# débloqués", "# points": "# points", "Mission: #%": "Mission : #%", "Required: #%": "Requis : #%",
    "Track #": "Piste #", "Wave #": "Vague #", "# degrees": "# degrés", "Slot #": "Emplacement #", "Slot # - Empty": "Emplacement # - vide", "Slot # - Level #": "Emplacement # - niveau #",
    "Extermination level # saved to slot #": "Niveau d'extermination # sauvegardé dans l'emplacement #",
    "State saved to slot #": "État sauvegardé dans l'emplacement #", "State loaded from slot #": "État chargé depuis l'emplacement #",
}
TITLES = {
    "OPTIONS": "OPTIONS", "GRAPHICS": "GRAPHISMES", "VOLUME": "VOLUME", "CONTROLS": "COMMANDES", "CONTROLLER": "MANETTE", "CONTROLLER-BINDINGS": "BOUTONS DE LA MANETTE",
    "DIFFICULTY": "DIFFICULTÉ", "NEW-DIFFICULTY": "DIFFICULTÉ", "SURVIVAL": "SURVIE", "COOP": "COOP", "COOP-LOBBY": "SALON", "COOP-PAUSE": "PAUSE", "COOP-SCORES": "SCORES",
    "COOP-RESULTS": "RÉSULTATS", "STATS": "STATISTIQUES", "ACHIEVEMENTS": "SUCCÈS", "UNLOCKED ACHIEVEMENTS": "SUCCÈS DÉBLOQUÉS", "REPLAYS": "REPLAYS",
    "COLONY ISOLATION": "EXTERMINATION", "EXTERMINATION LOAD": "CHARGER L'EXTERMINATION", "EXTERMINATION SAVE": "SAUVEGARDER L'EXTERMINATION", "LOAD": "CHARGER",
    "SAVE": "SAUVEGARDER", "PASSWORD": "MOT DE PASSE", "CONFIRM": "QUITTER", "NEW-CONFIRM": "NOUVELLE PARTIE", "RESTART-CONFIRM": "RECOMMENCER ?", "CHEATS": "TRICHE",
    "CREDITS": "CRÉDITS", "MISSION": "MISSION", "MAP": "CARTE", "SURVIVAL RESULTS": "RÉSULTATS DE SURVIE", "SURVIVAL-HISTORY": "HISTORIQUE DE SURVIE",
    "STATE SAVE": "SAUVEGARDER L'ÉTAT", "STATE LOAD": "CHARGER L'ÉTAT", "PROGRESS NOT SAVED": "NON SAUVEGARDÉ",
}

DUMP = """&0Vous pouvez refaire le plein d'armes
&0ici, mais nous ne pouvons rester en
&0vol stationnaire que &160 secondes&0 :
&0la zone va s'autodétruire.
#
&0Armez-vous avant que nous vous
&0récupérions."""
TUNNELS = """&0Nous avons arrêté les ventilateurs
&0un court instant. Entrez et armez-
&0vous avec la réserve cachée par les
&0détenus.
#
&0Vous avez environ &160 secondes&0."""
INORGANICS = """&0D'autres matériaux inorganiques ont
&0été détectés dans le vaisseau d'os.
&0Là encore, sans doute des munitions.
#
&0Vous avez &145 secondes&0 pour entrer
&0et faire le plein avant que nous
&0vous sortions de cette zone
&0dangereuse."""
BRIEFINGS = {
    "1.1.1": ("Entrée", """&0Dégagez l'entrée pour l'équipe de
&0largage des marines : retirez les
&0barricades de caisses et de barils et
&0éliminez tous les &1xénomorphes&0 que
&0vous croiserez.
#
&0Les &1barils&0 sont protégés pour le
&0transport : votre 9 mm ne les
&0entamera pas. Trouvez un autre
&0moyen."""),
    "1.1.2": ("Complexe extérieur", """&0Trouvez la salle de jonction
&0principale et activez les trois
&0panneaux de contrôle. Vous pourrez
&0ainsi pénétrer plus loin dans la
&0colonie.
#
&0Ramassez les &1charges sismiques&0 :
&0elles servent à détruire les
&1cloisons provisoires&0."""),
    "1.1.3": ("Dépôt de munitions 1", DUMP), "1.1.4": ("Dépôt de munitions 2", DUMP), "1.1.5": ("Dépôt de munitions 3", DUMP),
    "1.2.2": ("Salles de détente", """&0La reprise de la colonie avance
&0bien. Mais comme nous le craignions,
&0notre personnel de &1sécurité&0 est
&0infecté et doit être éliminé.
#
&0Allumez &1toutes les lumières&0,
&0détruisez tout ce qui vit et
&0repliez-vous pour que nous puissions
&0évacuer les corps et réoccuper la
&0zone."""),
    "1.3.1": ("Labo médical", """&0Une autre zone de la colonie est
&0totalement infectée.
#
&0Éliminez toutes les &1formes de vie
&1hostiles&0 pour que les marines
&0sécurisent la zone et emportent les
&0échantillons suspects à détruire.
#
&0Récupérez toutes les &1plaques
&1d'identité&0 : nous saurons ainsi
&0qu'aucun échantillon n'a disparu."""),
    "1.4.1": ("Garage", """&0Avant l'infection, des colons
&0voulaient faire sortir des
&0échantillons pour leur profit,
&0soi-disant pour la Compagnie.
#
&0Toutes les caisses passaient par le
&0garage. &1Détruisez toutes les caisses
&1et leur contenu&0 pour mettre fin à
&0ce trafic."""),
    "1.5.4": ("Niveau inférieur atmosphérique", """&0Cette section est un lieu idéal pour
&0stocker les cocons xénomorphes, aux
&0abords de ce que nous pensons être
&0le nid de la Reine.
#
&0Des &1synthétiques&0 ont été largués
&0pour protéger les colons, mais tous
&0les colons sont &1infectés&0. Les
&1synthétiques&0 montent toujours la
&0garde. Éliminez-les pour passer."""),
    "1.5.5": ("Passerelles de sécurité", """&0Vous pouvez refaire le plein ici.
&0La chaleur du processeur est
&0extrême et peut caler nos moteurs.
&0Nous ne tiendrons que &130 secondes&0."""),
    "1.6.1": ("Sous-sol atmosphérique", """&0Retrouvez tous les colons restants
&0et récupérez leurs &1plaques
&1d'identité&0 pour évaluer la vitesse
&0et l'ampleur de l'infection.
#
&0Nous pensons que ces &1colons&0 sont
&0vivants. Fouillez la zone à fond à
&0la recherche de nids où ils seraient
&0retenus."""),
    "1.6.2": ("Antre de la Reine", """&0Il semble que vous ayez trouvé la
&1Reine&0. Éliminez-la pour que nous
&0effacions toute trace de vie et
&0repeuplions la colonie.
#
&0Bonne chance."""),
    "2.1.1": ("Quartiers", """&0La prison est tombée aux mains d'une
&1nouvelle&0 souche de xénomorphes.
#
&0Détruisez tout ce qui vit et
&1trouvez les caches d'armes&0 des
&0anciens détenus. Que rien ne vous
&0arrête."""),
    "2.1.2": ("Cantine", """&0Ceci est une zone de haute sécurité.
#
&0Tous les prisonniers ont disparu.
&0Leurs &1plaques d'identité&0 sont
&0éparpillées dans la section.
#
&1Récupérez&0 toutes les &1plaques&0 pour
&0évaluer les capacités de cette
&0nouvelle souche."""),
    "2.1.3": ("Tour de réunion", """&0Il nous faut l'accès à la &1Tour de
&1réunion centrale&0. Vu l'âge des
&0machines, bien des panneaux des
&0plates-formes sont loin de leurs
&0mécanismes.
#
&1Abaissez tous les ascenseurs&0 et
&1ouvrez toutes les portes&0 pour
&0libérer l'accès à toute la tour."""),
    "2.2.2": ("Fonderie de plomb", """&0Faute d'entretien, de nombreuses
&1conduites de gaz sous pression&0 de
&0la fonderie se sont dégradées :
&0l'endroit est très dangereux.
#
&0Trouvez les panneaux qui alimentent
&0les &1jets de flammes&0 et &1coupez
&1le gaz&0."""),
    "2.4.2": ("Tunnels et conduits", TUNNELS), "2.4.3": ("Tunnels et conduits", TUNNELS),
    "2.3.1": ("Mine et fonte", """&0Encore une fois, tout indique un
&0trafic illégal d'échantillons vers
&0la Terre, pour le profit. C'était
&0totalement &1contraire&0 à la religion
&0de la prison.
#
&1Détruisez toutes les caisses&0 qui
&0pourraient contenir des échantillons
&0et tout être sur votre chemin."""),
    "2.3.2": ("Contrôle des fours", """&0La chaleur et la pression ont fait
&0éclater des conduites de vapeur :
&0la zone est très dangereuse.
#
&0Entrez, trouvez les panneaux de la
&1vapeur&0 et &1coupez-la&0 pour qu'une
&0équipe puisse suivre sans risque."""),
    "2.6.2": ("Moule à plomb", """&0Vous serez largué dans une zone
&0occupée par une &1souche canine&0 de
&0xénomorphes. Très dangereuse, elle a
&0fait échouer toutes nos tentatives.
#
&0Entrez et &1ouvrez toutes les zones&0
&0en ouvrant &1toutes les portes depuis
&1les panneaux&0 de la salle principale.
#"""),
    "2.6.3": ("Antre de la Reine", """&0La Reine a été localisée. Elle doit
&0mourir si nous voulons reconstruire
&0la prison pour d'autres détenus.
#
&1Détruisez-la&0 avec &1sa progéniture&0
&0pour que nous effacions toute trace
&0de cette chose."""),
    "3.1.1": ("Tunnels", """&0Nous pensons que l'infection est
&0venue de ce &1vaisseau d'os&0 à
&0l'abandon. Il faut l'explorer pour
&0trouver l'origine des xénomorphes
&0sur cette planète.
#
&0Utilisez les &1ascenseurs&0 bioméca-
&0niques et ouvrez la voie jusqu'à la
&0chambre du pilote."""),
    "3.2.1": ("Chambre du pilote", """&0Depuis ces salles, tout le vaisseau
&0d'os est accessible. Trouvez le
&1sas actif&0 pour aller plus loin.
#
&0Depuis ce point central, sécurisez
&0chaque section pour que nos équipes
&0puissent entrer librement."""),
    "3.3.1": ("Canyons et catacombes", """&0Lors d'une précédente tentative,
&0des souches &1canines&0 de xénomorphes
&0se sont échappées.
#
&0Cherchez les repaires où elles se
&0cachent et &1détruisez ces
&1xénomorphes&0."""),
    "3.2.2": ("Chambre du pilote", """&0Bien joué. Vous voici de retour au
&0centre du vaisseau, et vous avez
&0ouvert &1un autre sas&0.
#
&0Ne traînez pas. D'autres zones
&0restent à sécuriser et le temps
&0presse."""),
    "3.5.1": ("Secrets", """&0La dernière équipe de débarquement
&0a été capturée et infectée.
&0Retrouvez ces hommes et tuez-les,
&0pour qu'ils n'engendrent plus rien.
#
&0Récupérez leurs &1plaques&0 comme
&0preuve que chacun a été &1éliminé&0."""),
    "3.5.2": ("Inorganique 1", """&0Des matériaux inorganiques ont été
&0détectés près d'une zone peuplée de
&0xénomorphes adultes. Sans doute des
&0munitions.
#
&0Vous avez &145 secondes&0 pour entrer
&0et faire le plein avant que nous
&0vous sortions de là."""),
    "3.2.3": ("Chambre du pilote", """&0Vous revenez dans la &1salle
&1principale&0. Vos efforts ont ouvert
&0une nouvelle section à sécuriser.
#
&0Hélas, vous avez laissé entrer des
&1xénomorphes&0. Mieux vaut vous en
&1débarrasser&0 avant d'avancer."""),
    "3.7.1": ("Monte-charges", """&0Des &1synthétiques&0 ont été postés ici
&0pour &1dissuader&0 les &1trafiquants&0
&0d'échantillons. Impossible de les
&0retirer : ils tirent à vue.
#
&0D'après nos données, la Compagnie
&0peut se passer de ces... employés.
&1Éliminez-les&0 pour libérer la zone."""),
    "3.5.3": ("Inorganique 2", INORGANICS),
    "3.2.4": ("Chambre du pilote", """&0Vous revenez dans la salle
&0principale. Une nouvelle section
&0s'ouvre. Vu le nombre de guerriers,
&0vous êtes très loin dans le
&0vaisseau d'os."""),
    "3.8.1": ("Chambres des œufs", """&0Vous êtes &1près&0 de l'écloserie
&1centrale&0, qui contient de quoi
&0infecter n'importe quelle colonie.
#
&1Détruisez&0 tous les &1œufs&0 pour
&0l'avenir de ceux qui viendront en
&0ce lieu désolé."""),
    "3.2.5": ("Chambre du pilote", """&0Vous approchez des dernières
&0sections du &1vaisseau d'os&0.
&0Prudence : une &1Reine&0 serait en
&0train de bâtir un nid.
#
&1Nettoyez la salle principale&0 de
&0toute menace pour que nous
&0récupérions le pilote mort."""),
    "3.9.1": ("Antre de la Reine", """&0La dernière tâche est là.
#
&0Tout finit là où tout a commencé.
#
&0Vous &1devez&0 réussir.
#"""),
}

if __name__ == "__main__":
    write_pack("fr", "Français", UI, LEVELS, ARENAS, DIFFICULTIES, COUNTED, TITLES, BRIEFINGS,
               "Terminez la section {section}, niveau {level} : {name}",
               "Terminez la section {section}, niveau {level} ({name}) à 100 % : victimes, secrets et objectifs",
               "Terminez la section {section}, niveau {level} ({name}) en difficulté « {difficulty} »",
               "Trouvez et terminez la section {section}, ravitaillement {level} : {name}", "French")

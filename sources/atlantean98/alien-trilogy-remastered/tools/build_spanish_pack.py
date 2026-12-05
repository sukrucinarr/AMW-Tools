"""Write languages/es.txt, the Spanish language pack (see tools/pack_builder.py).

Usage: python tools/build_spanish_pack.py
"""
from pack_builder import write_pack

LEVELS = {
    "Entrance": "Entrada", "Outer Complex": "Complejo exterior", "Recreation Rooms": "Salas de recreo", "Medical Lab": "Laboratorio médico",
    "Garage": "Garaje", "Atmosphere Processor": "Procesador atmosférico", "Atmosphere Basement": "Sótano atmosférico",
    "Atmosphere Sub-level": "Subnivel atmosférico", "Queen's Lair": "Guarida de la Reina", "Queen's Lair 1": "Guarida de la Reina 1",
    "Queen's Lair 2": "Guarida de la Reina 2", "Queen's Lair 3": "Guarida de la Reina 3", "Ammunition Dump": "Depósito de munición",
    "Ammunition Dump 2": "Depósito de munición 2", "Ammunition Dump 3": "Depósito de munición 3", "Security Catwalks": "Pasarelas de seguridad",
    "Living Quarters": "Zona de viviendas", "Canteen": "Comedor", "Meeting Tower": "Torre de reuniones", "Leadworks": "Fundición de plomo",
    "Mining and Smelting": "Minería y fundición", "Furnace Controls": "Control de hornos", "Lead Mould": "Molde de plomo",
    "Tunnels and Ducts": "Túneles y conductos", "Tunnels and Ducts 1": "Túneles y conductos 1", "Tunnels and Ducts 2": "Túneles y conductos 2",
    "Tunnels": "Túneles", "Canyons and Catacombs": "Cañones y catacumbas", "Secrets": "Secretos", "Drop Lifts": "Montacargas",
    "Egg Chambers": "Cámaras de huevos", "Inorganics 1": "Inorgánicos 1", "Inorganics 2": "Inorgánicos 2", "Pilot's Chamber": "Cámara del piloto",
}
ARENAS = {"Colony Hive": "Colmena de la colonia", "Foundry Lair": "Guarida de la fundición", "Derelict Lair": "Guarida del pecio"}
DIFFICULTIES = {"Acid Reign": "Reino del ácido", "Raging Terror": "Terror furioso", "Xenomania": "Xenomanía"}

UI = {
    "Continue": "Continuar", "Continue from mission": "Continuar desde la misión", "with your saved equipment.": "con tu equipo guardado.",
    "Return to your current game.": "Volver a la partida actual.", "Resume Game": "Reanudar", "Start": "Empezar",
    "Choose a difficulty and begin the solo campaign.": "Elige una dificultad y empieza la campaña individual.", "Extermination": "Exterminio",
    "Hunt Xenomorphs with a squad of Alien Handlers across three Colony missions.": "Caza xenomorfos con un pelotón de domadores en tres misiones de la colonia.",
    "Survival": "Supervivencia", "Fight waves in Classic Survival or face five Queens in Queen's Revenge!": "Resiste oleadas en Supervivencia clásica o enfréntate a cinco Reinas en «¡La venganza de la Reina!».",
    "Custom Maps": "Mapas propios", "Custom map support is planned for a future update.": "Los mapas propios llegarán en una futura actualización.",
    "Online Co-Op": "Cooperativo en línea", "Online Co-op": "Cooperativo en línea",
    "Host or join the full campaign or either Survival mode with a friend.": "Juega la campaña o un modo Supervivencia con un amigo, como anfitrión o invitado.",
    "Load": "Cargar", "Choose an end-of-mission save and restore your equipment and progress.": "Elige una partida guardada al final de una misión y recupera equipo y progreso.",
    "Options": "Opciones", "Adjust graphics, display, audio, and controls.": "Gráficos, pantalla, sonido y controles.",
    "Enter Password": "Contraseña", "Enter an original level password or cheat code.": "Introduce una contraseña del juego original o un truco.",
    "Stats": "Estadísticas", "Review campaign progress, Survival records, and achievements.": "Progreso, récords de Supervivencia y logros.",
    "Replays": "Repeticiones", "Watch recorded gameplay and open its screenshots.": "Mira partidas grabadas y sus capturas.",
    "Exit": "Salir", "Close Alien Trilogy and return to Windows.": "Cerrar Alien Trilogy y volver a Windows.",
    "F1: Options": "F1: Opciones", "Arrow keys: select/change   Enter: confirm   Esc: back": "Flechas: elegir/cambiar   Intro: aceptar   Esc: volver",
    "Victory": "Victoria", "Campaign missions cleared": "Misiones superadas", "Perfect": "Perfecto", "Survival runs": "Partidas de Supervivencia", "Wins": "Victorias",
    "Survival kills": "Bajas en Supervivencia", "Deaths": "Muertes", "Ammo used": "Munición usada", "Minutes played": "Minutos jugados", "Best score": "Mejor puntuación",
    "Best waves": "Más oleadas", "Achievements": "Logros", "Points": "Puntos", "Saved replays": "Repeticiones guardadas",
    "Continue Extermination - Level": "Continuar exterminio - nivel", "3: Queen's Lair": "3: Guarida de la Reina", "Play Extermination": "Jugar exterminio",
    "Load Extermination": "Cargar exterminio", "Back": "Volver", "Continue Extermination": "Continuar exterminio",
    "Clear three Colony decks, recover crew ID tags and defeat the Queen.": "Limpia tres cubiertas de la colonia, recupera las placas de la tripulación y mata a la Reina.",
    "Pick up from the Extermination level you reached (its own save, apart from the story and co-op).": "Sigue desde el nivel de exterminio alcanzado (partida aparte de la historia y el cooperativo).",
    "Play the Extermination level saved in this slot.": "Jugar el nivel de exterminio de esta ranura.",
    "Save this Extermination level to this slot (you restart it from its beginning).": "Guardar este nivel aquí (empezará desde el principio).",
    "Save this Extermination level to one of Extermination's own slots.": "Guardar este nivel en una ranura de exterminio.",
    "Load a level from Extermination's own save slots.": "Cargar un nivel de las ranuras de exterminio.",
    "Play an Extermination level from one of its three save slots.": "Jugar un nivel de una de las tres ranuras.",
    "Extermination level": "Nivel de exterminio", "saved to slot": "guardado en la ranura",
    "Watch Replay": "Ver repetición", "Screenshots": "Capturas", "Older Replay": "Repetición anterior", "Newer Replay": "Repetición siguiente",
    "Unlocked Achievements": "Logros desbloqueados", "All Achievements": "Todos los logros", "Survival Run History": "Historial de Supervivencia",
    "Previous achievement": "Logro anterior", "Next achievement": "Logro siguiente", "No recorded gameplay yet.": "Aún no hay partidas grabadas.",
    "No achievements unlocked yet.": "Aún no hay logros.", "points": "puntos", "Unlocked": "Desbloqueado", "Locked": "Bloqueado", "/101 unlocked": "/101 desbloqueados",
    "No Survival runs recorded.": "Aún no hay partidas de Supervivencia.", "Run History": "Historial", "Previous run": "Partida anterior", "Next run": "Partida siguiente",
    "Main menu": "Menú principal", "Play the selected recorded mission or Survival run.": "Reproducir la grabación elegida.",
    "Open the screenshot folder for this replay.": "Abrir la carpeta de capturas de esta repetición.", "Select an older recording.": "Grabación anterior.",
    "Select a more recent recording.": "Grabación siguiente.", "Browse the achievements you have earned.": "Ver tus logros.",
    "Browse the full achievement list and its requirements.": "Ver todos los logros y sus requisitos.",
    "Review kills, accuracy, waves, and score for each recorded run.": "Bajas, puntería, oleadas y puntos de cada partida.",
    "View the previous achievement in this list.": "Logro anterior de la lista.", "View the next achievement in this list.": "Logro siguiente de la lista.",
    "View an older Survival run.": "Partida de Supervivencia anterior.", "View a more recent Survival run.": "Partida de Supervivencia siguiente.",
    "No screenshots for this replay yet.": "Aún no hay capturas de esta repetición.", "Could not open the screenshots folder.": "No se pudo abrir la carpeta de capturas.",
    "Replay data could not be played.": "No se pudo reproducir la repetición.", "Replay recording stopped": "Grabación detenida",
    "Arena": "Arena", "Xeno Skulls": "Calaveras xeno", "Play Classic Survival": "Supervivencia clásica", "Play Queen's Revenge!": "¡La venganza de la Reina!",
    "Scoring Skulls": "Calaveras de puntuación", "Fun Skulls": "Calaveras de diversión", "ON": "SÍ", "OFF": "NO", "No score": "Sin puntos",
    "Survive ten waves and defeat the final Queen in the selected arena.": "Sobrevive a diez oleadas y mata a la Reina final en la arena elegida.",
    "Cycle between Colony Hive, Foundry Lair, and Derelict Lair.": "Colmena de la colonia, Guarida de la fundición o Guarida del pecio.",
    "Start with all five weapons and defeat five Queens in one wave.": "Empieza con las cinco armas y mata a cinco Reinas en una oleada.",
    "Choose modifiers for your next Survival run.": "Modificadores para la próxima partida.", "Increase the challenge for a higher final score.": "Más dificultad para más puntos.",
    "Change the rules for fun and disable scoring for the run.": "Cambia las reglas por diversión; la partida no puntúa.",
    "Enabling any Fun Skull makes the run unscored.": "Con una calavera de diversión, la partida no puntúa.",
    "Arena map unavailable": "Mapa de la arena no disponible", "White: start\nAmber: elevators": "Blanco: salida\nÁmbar: ascensores",
    "Missing arena files for": "Faltan archivos de arena:", "Classic Survival": "Supervivencia clásica", "Queen's Revenge!": "¡La venganza de la Reina!", "Campaign": "Campaña",
    "Host game": "Crear partida", "Host IP": "IP del anfitrión", "Paste invitation code": "Pegar código de invitación", "Invitation code: pasted": "Código de invitación: pegado",
    "Join game": "Unirse", "Difficulty": "Dificultad", "TCP port": "Puerto TCP", "Mode": "Modo", "Mode: Campaign": "Modo: campaña",
    "Mode: Classic Survival": "Modo: supervivencia clásica", "Mode: Queen's Revenge!": "Modo: ¡la venganza de la Reina!", "Start session": "Iniciar sesión",
    "Copy invitation code": "Copiar código de invitación", "Leave lobby": "Salir de la sala", "Ready - waiting": "Listo - esperando", "Ready": "Listo",
    "Scores": "Puntos", "Exit to main menu": "Menú principal", "Return to co-op lobby": "Volver a la sala", "Disconnect": "Desconectar", "TEAM SCORE": "PUNTOS DEL EQUIPO",
    "Open a lobby using the selected mode and arena.": "Abrir una sala con el modo y la arena elegidos.", "Choose the campaign or a Survival mode.": "La campaña o un modo Supervivencia.",
    "Enter the host's IP address before joining.": "Introduce la IP del anfitrión antes de unirte.",
    "Connect using the host's address, TCP port, and invitation code.": "Conectar con la dirección, el puerto TCP y el código del anfitrión.",
    "Set the connection port. Both players must use the same port.": "Puerto de conexión. Ambos jugadores deben usar el mismo.",
    "Start the selected mode once your teammate is ready.": "Iniciar el modo cuando tu compañero esté listo.",
    "Copy the session invitation to share with your teammate.": "Copiar la invitación para tu compañero.",
    "Close your connection and return to the main menu.": "Cerrar la conexión y volver al menú.",
    "You are ready. The host can start the campaign.": "Estás listo. El anfitrión puede empezar.", "Tell the host you are ready to play.": "Avisar al anfitrión de que estás listo.",
    "View the team's points, kills, and deaths.": "Puntos, bajas y muertes del equipo.", "Return to the lobby with your teammate after the campaign.": "Volver a la sala tras la campaña.",
    "Leave the co-op session and return to the main menu.": "Salir del cooperativo y volver al menú.",
    "The host advances after a pass or retries a failed mission.": "El anfitrión sigue tras superar la misión o la repite si falla.",
    "Paste the invitation code shared by the host.": "Pega el código del anfitrión.", "Set the difficulty for the next hosted campaign.": "Dificultad de la próxima campaña que crees.",
    "Type the host IPv4 address. Enter to finish.": "Escribe la IPv4 del anfitrión. Intro para terminar.", "Type TCP port (1-65535). Enter to finish.": "Escribe el puerto TCP (1-65535). Intro para terminar.",
    "Unavailable during co-op": "No disponible en cooperativo", "Cheats unavailable in co-op": "Trucos no disponibles en cooperativo",
    "Cheats are disabled during online co-op.": "Los trucos están desactivados en cooperativo.",
    "9mm Pistol": "Pistola de 9 mm", "Shotgun": "Escopeta", "Flamethrower": "Lanzallamas", "Pulse Rifle": "Rifle de pulsos", "Smart Gun": "Smartgun", "Smartgun": "Smartgun",
    "Pulse rifle": "Rifle de pulsos", "Pistol": "Pistola", "9mm automatic": "Automática de 9 mm", "Batteries": "Baterías", "Mission": "Misión", "Save Game": "Guardar",
    "Load Game": "Cargar", "Exit Game": "Salir del juego", "Selected": "Equipada", "Available": "Disponible", "Not available": "No disponible", "Ammunition": "Munición",
    "Clips": "Cargadores", "Inspect this weapon and equip it if you own it.": "Examinar el arma y equiparla si la tienes.",
    "Check available batteries and use one on a nearby compatible panel.": "Ver las baterías y usar una en un panel cercano.",
    "Review mission objectives and the map if you have the Auto Mapper.": "Objetivos de la misión y mapa, si tienes el automapa.",
    "End the current session and return to the title screen.": "Terminar la partida y volver a la pantalla de título.", "Return to the title screen.": "Volver a la pantalla de título.",
    "Open the confirmation to quit Alien Trilogy.": "Salir de Alien Trilogy.", "batteries available": "baterías disponibles", "Weapon not available": "Arma no disponible",
    "You have not collected this weapon.": "Todavía no tienes esta arma.",
    "Retry Mission": "Repetir misión", "Quit Game": "Salir del juego", "Continue game": "Continuar", "Save game": "Guardar",
    "MISSION ASSESSMENT": "INFORME DE MISIÓN", "Aliens": "Aliens", "ENTER PASSWORD": "CONTRASEÑA", "LEVEL PASSWORD": "CONTRASEÑA DEL NIVEL",
    "MISSION COMPLETE": "MISIÓN CUMPLIDA", "MISSION FAILED": "MISIÓN FALLIDA", "Required": "Necesario",
    "Continue to the mission result options.": "Ir a las opciones de fin de misión.", "Reveal the full mission statistics.": "Mostrar todas las estadísticas.",
    "Restart the failed mission from its entrance.": "Empezar la misión fallida desde el principio.", "Proceed to the next mission.": "Pasar a la siguiente misión.",
    "Choose a slot for your mission progress and equipment.": "Elige una ranura para el progreso y el equipo.", "Progress and carried loot saved.": "Progreso y equipo guardados.",
    "Enter": "Aceptar", "Submit the entered level password or cheat code.": "Aceptar la contraseña o el truco.", "CHEATS ACTIVATED": "TRUCOS ACTIVADOS",
    "INVALID PASSWORD": "CONTRASEÑA INCORRECTA", "Progress not saved": "Progreso sin guardar", "Continue without saving": "Continuar sin guardar",
    "Your progress is not saved. Quitting before your next save loses this mission.": "Tu progreso no está guardado. Si sales antes de guardar, perderás esta misión.",
    "Player indestructible: On": "Invencible: sí", "Player indestructible: Off": "Invencible: no", "Unlimited ammunition: On": "Munición infinita: sí",
    "Unlimited ammunition: Off": "Munición infinita: no", "Gimme weapons": "Todas las armas", "Starting level": "Nivel inicial", "Player indestructible": "Invencible",
    "Toggle protection from damage.": "Activar o no la protección contra el daño.", "Unlimited ammunition": "Munición infinita", "Toggle unlimited ammunition.": "Activar o no la munición infinita.",
    "Grant all weapons.": "Conseguir todas las armas.", "Choose which mission a new campaign starts on.": "Misión inicial de una campaña nueva.",
    "Manage the cheats unlocked by password.": "Gestionar los trucos desbloqueados por contraseña.",
    "SFX and music": "Efectos y música", "Controls": "Controles", "Camera Sway": "Balanceo de cámara", "Graphics": "Gráficos", "Credits": "Créditos",
    "Language": "Idioma", "Cheats": "Trucos", "Volume": "Volumen", "Difficulty (Locked)": "Dificultad (bloqueada)", "Camera Sway: On": "Balanceo de cámara: sí",
    "Camera Sway: Off": "Balanceo de cámara: no", "Choose the language the game is shown in. Language packs go in the languages folder.": "Idioma del juego. Los paquetes de idioma van en la carpeta «languages».",
    "Adjust sound effects, music, and headphone audio.": "Efectos de sonido, música y audio para auriculares.", "Set keyboard, mouse, and controller inputs.": "Teclado, ratón y mando.",
    "Choose the default difficulty for a new campaign.": "Dificultad de una campaña nueva.", "Toggle camera and weapon movement while walking or running.": "Movimiento de cámara y arma al andar o correr.",
    "Set the display mode, rendering quality, and frame rate.": "Modo de pantalla, calidad y fotogramas por segundo.",
    "Read the credits for Alien Trilogy: Remastered and the original game.": "Créditos de Alien Trilogy: Remastered y del juego original.",
    "Scroll to see the credits: Alien Trilogy: Remastered, then the original game.": "Desplázate: Alien Trilogy: Remastered y luego el original.",
    "Return to the main menu.": "Volver al menú principal.", "Return to the previous menu.": "Volver al menú anterior.",
    "Difficulty stays locked for the current campaign.": "En esta campaña la dificultad no cambia.", "Difficulty is locked for this campaign.": "La dificultad de esta campaña está bloqueada.",
    "selected for the next mission": "elegida para la siguiente misión", "Select the easiest campaign difficulty.": "La dificultad más fácil.",
    "Select the standard campaign difficulty.": "La dificultad normal.", "Select the hardest campaign difficulty.": "La dificultad más difícil.",
    "Save anywhere: On": "Guardar en cualquier sitio: sí", "Save anywhere: Off": "Guardar en cualquier sitio: no", "Save anywhere": "Guardar en cualquier sitio",
    "Save and load the campaign at any moment from the pause menu (F5 saves, F8 loads). Off keeps the original saving.":
        "Guarda y carga la campaña cuando quieras desde el menú de pausa (F5 guarda, F8 carga). «No» mantiene el guardado original.",
    "Save State": "Guardar estado", "Load State": "Cargar estado", "Save the game exactly as it is now.": "Guardar la partida tal como está.",
    "Return to a moment you saved.": "Volver a un momento guardado.", "Save the game exactly as it is now to this slot.": "Guardar la partida tal como está en esta ranura.",
    "Return to the moment saved in this slot.": "Volver al momento de esta ranura.", "Save anywhere is off (Options)": "Guardar en cualquier sitio está desactivado (Opciones)",
    "Save states are for the solo campaign only": "Solo en la campaña individual", "Cannot save now": "No se puede guardar ahora", "Cannot save while dead": "No se puede guardar muerto",
    "Cannot save with a facehugger attached": "No se puede guardar con un facehugger en la cara", "This slot has no save state": "Esta ranura está vacía",
    "This save state is from another version of the game": "Esta partida es de otra versión del juego", "This save state is damaged": "Esta partida está dañada",
    "This file is not a save state": "Este archivo no es una partida guardada", "The saved mission is not installed": "La misión guardada no está instalada",
    "This save state is from a different map": "Esta partida es de otro mapa",
    "Fire": "Disparar", "Grenade / secondary fire": "Granada / disparo secundario", "Use": "Usar", "Next weapon": "Arma siguiente", "Previous weapon": "Arma anterior",
    "Sprint": "Correr", "Objectives": "Objetivos", "Auto mapper": "Automapa", "Auto Mapper": "Automapa", "Pause": "Pausa", "Forward": "Avanzar", "Backward": "Retroceder",
    "Strafe left": "Paso a la izquierda", "Strafe right": "Paso a la derecha", "Restart": "Reiniciar", "Left mouse": "Botón izquierdo", "Right mouse": "Botón derecho",
    "Middle mouse": "Botón central", "Mouse sensitivity": "Sensibilidad del ratón", "Invert mouse: On": "Invertir ratón: sí", "Invert mouse: Off": "Invertir ratón: no",
    "Invert mouse": "Invertir ratón", "Restore defaults": "Restablecer", "Controller settings": "Ajustes del mando",
    "Choose a new keyboard or mouse input for this action.": "Elige una tecla o botón del ratón para esta acción.", "Press a key or mouse button. Esc cancels.": "Pulsa una tecla o botón. Esc cancela.",
    "Adjust how fast the camera turns when you move the mouse. Go below 1.0 for high-DPI mice.": "Velocidad de giro de la cámara con el ratón. Baja de 1.0 para ratones de muchos DPI.", "Reverse vertical mouse look.": "Invertir el eje vertical del ratón.",
    "Reset the controls to their default settings.": "Restablecer los controles.", "Adjust controller aim, vibration, and button bindings.": "Puntería, vibración y botones del mando.",
    "Controller: On": "Mando: sí", "Controller: Off": "Mando: no", "Horizontal sensitivity": "Sensibilidad horizontal", "Vertical sensitivity": "Sensibilidad vertical",
    "Invert look: On": "Invertir vista: sí", "Invert look: Off": "Invertir vista: no", "Stick deadzone": "Zona muerta del stick", "Vibration": "Vibración", "Vibration: Off": "Vibración: no",
    "Remap buttons": "Asignar botones", "Test vibration": "Probar vibración", "Restore controller defaults": "Restablecer el mando", "Restore default layout": "Restablecer botones",
    "No controller connected": "No hay mando", "Controller": "Mando", "Enable or disable controller input.": "Activar o no el mando.",
    "Adjust how fast the right stick turns the camera.": "Velocidad de giro con el stick derecho.", "Adjust how fast the right stick looks up and down.": "Velocidad vertical con el stick derecho.",
    "Invert look": "Invertir vista", "Reverse vertical camera movement on the right stick.": "Invertir el eje vertical del stick derecho.",
    "Set how far a stick must move before it responds.": "Recorrido del stick antes de responder.", "Adjust controller rumble strength.": "Fuerza de la vibración.",
    "Choose a controller input for each action.": "Un botón para cada acción.", "Play a short rumble on the connected controller.": "Vibración corta del mando.",
    "Reset controller settings and bindings.": "Restablecer ajustes y botones del mando.", "Reset controller bindings to the default layout.": "Restablecer los botones.",
    "Assign a different controller input to this action.": "Asignar otro botón a esta acción.", "Shows the currently detected controller.": "Mando detectado.",
    "Testing vibration": "Probando vibración", "Vibration is off": "La vibración está desactivada", "Press a button/trigger.": "Pulsa un botón o gatillo.",
    "or Esc cancels.": "o Esc para cancelar.", "Default layout restored": "Botones restablecidos", "Navigate": "Moverse", "Choose": "Elegir", "Assign": "Asignar",
    "Button assigned": "Botón asignado", "Select": "Elegir", "Confirm": "Aceptar", "Use / select": "Usar / elegir", "Resume": "Reanudar",
    "Controller disconnected": "Mando desconectado", "Vibration is unavailable on this controller connection": "Vibración no disponible con esta conexión",
    "Hit vibration: Off": "Vibración al recibir daño: no", "Hit vibration: Light": "Vibración al recibir daño: suave", "Hit vibration: Strong": "Vibración al recibir daño: fuerte",
    "Hit vibration": "Vibración al recibir daño", "Rumble when you are hurt: Strong follows the damage, Light is a fixed short pulse.": "Vibración al recibir daño: «fuerte» depende del daño, «suave» es un pulso corto.",
    "Left stick": "Stick izquierdo", "Right stick": "Stick derecho", "D-pad up": "Cruceta arriba", "D-pad down": "Cruceta abajo", "D-pad left": "Cruceta izquierda", "D-pad right": "Cruceta derecha",
    "Sound Effects": "Efectos de sonido", "Disc Music": "Música del CD", "Spatial audio: Headphones": "Audio espacial: auriculares", "Spatial audio: Stereo": "Audio espacial: estéreo",
    "Spatial audio": "Audio espacial", "Adjust the volume of effects, weapons, and menu sounds.": "Volumen de efectos, armas y menús.",
    "Adjust the volume of the original soundtrack.": "Volumen de la banda sonora original.", "Switch between headphone spatial audio and stereo.": "Audio espacial para auriculares o estéreo.",
    "Audio device could not start": "No se pudo iniciar el dispositivo de audio",
    "Display: Windowed": "Pantalla: ventana", "Display: Borderless fullscreen": "Pantalla: completa sin bordes", "Display: Fullscreen": "Pantalla: completa",
    "Resolution": "Resolución", "Rendering: Full resolution": "Renderizado: resolución completa", "Rendering: Performance": "Renderizado: rendimiento", "Graphics API": "API gráfica",
    "Software": "Software", "Field of view": "Campo de visión", "degrees": "grados", "Aspect ratio": "Relación de aspecto", "Frame rate": "Fotogramas por segundo",
    "Frame rate: Unlimited": "Fotogramas por segundo: sin límite", "Vertical sync: On": "Sincronización vertical: sí", "Vertical sync: Off": "Sincronización vertical: no",
    "Antialiasing: Off (GPU only)": "Antialiasing: no (solo GPU)", "Antialiasing": "Antialiasing", "Antialiasing: Off": "Antialiasing: no", "Monitor": "Monitor",
    "Primary display": "Monitor principal", "Texture filtering: Nearest (software)": "Filtrado: ninguno (software)", "Texture filtering: Bilinear": "Filtrado: bilineal",
    "Texture filtering: Nearest (original)": "Filtrado: ninguno (original)", "Performance display: On (F10)": "Indicador de rendimiento: sí (F10)",
    "Performance display: Off (F10)": "Indicador de rendimiento: no (F10)", "Crosshair: Off": "Punto de mira: no", "Crosshair: Static": "Punto de mira: fijo",
    "HD textures: On": "Texturas HD: sí", "HD textures: Off": "Texturas HD: no", "HD textures": "Texturas HD", "HD Texture Pack": "Pack de texturas HD",
    "Use ElectronicRave's HD texture pack, placed in the textures folder. Needs a GPU renderer. Off keeps the original textures.": "Usa el pack de texturas HD de ElectronicRave, en la carpeta «textures». Necesita renderizado por GPU. «No» mantiene las texturas originales.",
    "HD textures require DirectX 11, DirectX 12 or Vulkan": "Las texturas HD necesitan DirectX 11, DirectX 12 o Vulkan",
    "Free look: On": "Vista libre: sí", "Free look: Off": "Vista libre: no", "Free look": "Vista libre", "Look (hold)": "Mirar (mantener)",
    "Look up and down with the mouse or right stick. Off is the original: hold Look (hold) and use Forward/Back.": "Mira arriba y abajo con el ratón o el stick derecho. «No» es el original: mantén «Mirar» y usa Avanzar/Retroceder.",
    "CRT filter: Off": "Filtro CRT: no",
    "CRT filter: Game": "Filtro CRT: juego",
    "CRT filter: Map": "Filtro CRT: mapa",
    "CRT filter: Both": "Filtro CRT: ambos",
    "CRT filter": "Filtro CRT",
    "Scanlines and a tube's soft edges over the game, the Auto Mapper or both, like an old TV.": "Líneas de escaneo y los bordes suaves de un tubo sobre el juego, el mapa o ambos, como una tele antigua.",
    "Draw distance: Original": "Distancia de visión: original",
    "Draw distance: Far": "Distancia de visión: lejos",
    "Draw distance: Farther": "Distancia de visión: más lejos",
    "Draw distance: Farthest": "Distancia de visión: máxima",
    "Draw distance": "Distancia de visión",
    "How far the levels stay lit before fading to black. Original is the original game's short fade.": "Hasta dónde siguen iluminados los niveles antes de fundirse a negro. «Original» es el fundido corto del juego original.",
    "Always run: On": "Correr siempre: sí",
    "Always run: Off": "Correr siempre: no",
    "Always run": "Correr siempre",
    "Run without holding Sprint. Holding Sprint then walks instead.": "Corre sin mantener «Correr». Mantenerlo hace entonces caminar.",
    "Enemy flinching: Original": "Retroceso enemigo: original",
    "Enemy flinching: Reduced": "Retroceso enemigo: reducido",
    "Enemy flinching": "Retroceso enemigo",
    "Reduced: enemies flinch on one hit in four instead of every hit, so steady fire can't keep them stunned. Damage is unchanged.": "«Reducido»: los enemigos retroceden en uno de cada cuatro impactos en vez de en cada uno, el fuego continuo ya no los paraliza. El daño no cambia.",
    "Mouse 4": "Botón 4",
    "Mouse 5": "Botón 5",
    "Wheel up": "Rueda arriba",
    "Wheel down": "Rueda abajo",
    "Restart Mission": "Reiniciar misión",
    "Start this mission again from its entrance, with the equipment you brought into it.": "Empieza esta misión desde el principio, con el equipo que tenías al entrar.",
    "Scroll the briefing with Up/Down or the mouse wheel.": "Desplaza el informe con Arriba/Abajo o la rueda del ratón.",
    "Record replays: On": "Grabar repeticiones: sí",
    "Record replays: Off": "Grabar repeticiones: no",
    "Record replays": "Grabar repeticiones",
    "Delete Replay": "Borrar repetición",
    "Delete All Replays": "Borrar todas las repeticiones",
    "Record each mission and Survival run to watch later from this page. Off saves disk space.": "Graba cada misión y partida de Supervivencia para verlas desde esta página. «No» ahorra espacio en disco.",
    "Delete this replay for good. Its screenshots are kept.": "Borra esta repetición para siempre. Sus capturas se conservan.",
    "Keep this replay.": "Conservar esta repetición.",
    "Delete every replay for good. Screenshots are kept.": "Borra todas las repeticiones para siempre. Las capturas se conservan.",
    "Keep your replays.": "Conservar tus repeticiones.",
    "Replay deleted": "Repetición borrada",
    "All replays deleted": "Todas las repeticiones borradas",
    "The replay could not be deleted": "No se pudo borrar la repetición",
    "Weapon switch: Original": "Cambio de arma: original",
    "Weapon switch: Fast": "Cambio de arma: rápido",
    "Weapon switch": "Cambio de arma",
    "Level fades: On": "Fundidos de nivel: sí",
    "Level fades: Off": "Fundidos de nivel: no",
    "Level fades": "Fundidos de nivel",
    "Original lowers the gun out of view and raises the next one, as the original. Fast swaps at once.": "«Original» baja el arma fuera de la vista y sube la siguiente, como el original. «Rápido» cambia al instante.",
    "Fade in as a level starts, and turn round in the lift as it fades out at the exit. Off loads at once.": "Fundido al empezar un nivel, y giro en el ascensor mientras se funde a negro en la salida. «No» carga al instante.",
    "Brightness": "Brillo", "# (original)": "# (original)",
    "Contrast": "Contraste",
    "Gamma": "Gamma",
    "Highlights": "Luces",
    "Midtones": "Medios tonos",
    "Shadows": "Sombras",
    "OK": "OK",
    "Stretch or soften the difference between dark and light. 0 is the original.": "Acentúa o suaviza la diferencia entre oscuro y claro. 0 es el original.",
    "Lift or deepen the middle of the range without touching black and white. 0 is the original.": "Aclara u oscurece el centro de la gama sin tocar el negro ni el blanco. 0 es el original.",
    "Brighten or dim the lightest parts. 0 is the original.": "Aclara o atenúa las partes más claras. 0 es el original.",
    "Brighten or dim the middle shades. 0 is the original.": "Aclara o atenúa los medios tonos. 0 es el original.",
    "Lift or deepen the darkest parts. 0 is the original.": "Aclara u oscurece las partes más oscuras. 0 es el original.",
    "Keep these settings and return to Graphics.": "Guarda estos ajustes y vuelve a Gráficos.",
    "Brightness, contrast, gamma, highlights, midtones and shadows, with the game shown live as you change them.": "Brillo, contraste, gamma, luces, medios tonos y sombras, con el juego visible en directo mientras los cambias.",
    "Make the levels lighter or darker. 5 is the original; the HUD stays as it is.": "Aclara u oscurece los niveles. 5 es el original; la interfaz no cambia.",
    "Reload": "Recargar",
    "Crosshair: Reactive": "Punto de mira: dinámico", "Crosshair": "Punto de mira", "Damage flash: On": "Destello de daño: sí", "Damage flash: Off": "Destello de daño: no",
    "Damage flash": "Destello de daño", "Flash the edges of the screen red when you are hurt. Off keeps the original look.": "Los bordes de la pantalla se ponen rojos al recibir daño. «No» mantiene el aspecto original.",
    "Display": "Pantalla", "Switch between windowed, borderless fullscreen, and fullscreen.": "Ventana, pantalla completa sin bordes o completa.",
    "Choose the game's display resolution.": "Resolución del juego.", "Rendering": "Renderizado",
    "Choose full-resolution rendering or reduce rendering cost in Performance mode.": "Resolución completa, o renderizado ligero en modo rendimiento.",
    "Choose a renderer. Restart the game to apply the change.": "Elige el renderizador. Se aplica al reiniciar.",
    "Adjust how much of the world is visible. HUD size stays the same.": "Cuánto mundo se ve. La interfaz no cambia de tamaño.", "Choose the shape of the gameplay area.": "Forma del área de juego.",
    "Set a maximum frame rate or allow unlimited FPS.": "Límite de fotogramas, o sin límite.", "Vertical sync": "Sincronización vertical",
    "Sync presentation to the monitor to reduce tearing.": "Sincronizar con el monitor para evitar cortes.", "Smooth geometry edges with MSAA on a GPU renderer.": "Suavizar bordes con MSAA (GPU).",
    "Choose which monitor displays the game.": "Monitor del juego.", "Texture filtering": "Filtrado de texturas",
    "Choose sharp original pixels or smoother bilinear textures.": "Píxeles nítidos originales o texturas suavizadas.", "Performance display": "Indicador de rendimiento",
    "Show or hide FPS and frame time. You can also press F10.": "Mostrar los fotogramas por segundo. También con F10.",
    "Reactive: a crosshair for each weapon that opens as you fire and move and turns red on a target.": "Dinámico: un punto de mira por arma que se abre al disparar y moverte y se pone rojo sobre un objetivo.",
    "Bilinear filtering requires DirectX 11, DirectX 12 or Vulkan": "El filtrado bilineal necesita DirectX 11, DirectX 12 o Vulkan",
    "MSAA requires DirectX 11, DirectX 12 or Vulkan": "El MSAA necesita DirectX 11, DirectX 12 o Vulkan", "Restart the game to apply the graphics API.": "Reinicia el juego para cambiar la API gráfica.",
    "Display mode unavailable. Using borderless fullscreen.": "Modo no disponible. Se usa pantalla completa sin bordes.", "Auto": "Auto",
    "No": "No", "Yes": "Sí", "Slot": "Ranura", "- Empty": "- vacía", "- Level": "- nivel", "Empty": "Vacía", "This slot is empty.": "Esta ranura está vacía.",
    "No valid progress save is available.": "No hay ninguna partida válida.", "Could not save to this slot.": "No se pudo guardar aquí.",
    "Load campaign progress and equipment from this slot.": "Cargar progreso y equipo de esta ranura.", "Save the next mission and your carried equipment to this slot.": "Guardar la siguiente misión y el equipo aquí.",
    "Replace the current mission and choose a difficulty for a new campaign.": "Dejar la partida y elegir la dificultad de una campaña nueva.",
    "Keep your current campaign.": "Seguir con la campaña actual.", "Restart this mission from its entrance.": "Empezar esta misión desde el principio.",
    "Keep playing from your current position.": "Seguir desde donde estás.", "Close the game. Progress since your last save will be lost.": "Cerrar el juego. Se perderá lo jugado desde la última partida guardada.",
    "Cancel and return to the previous screen.": "Cancelar y volver.", "Close the map and return to the game.": "Cerrar el mapa y volver al juego.",
    "Eggs": "Huevos", "Facehuggers": "Facehuggers", "Chestbursters": "Chestbursters", "Bambi aliens": "Aliens bambi", "Warriors": "Guerreros", "Queen": "Reina",
    "Ceiling aliens": "Aliens del techo", "Colonists": "Colonos", "Guards": "Guardias", "Soldiers": "Soldados", "Synthetics": "Sintéticos", "Handlers": "Domadores",
    "Explosive barrels": "Barriles explosivos", "Crates": "Cajas", "Reinforced barricades": "Barricadas reforzadas", "Control panels": "Paneles de control",
    "Doors unlocked": "Puertas abiertas", "Lifts activated": "Ascensores activados", "ID tags": "Placas de identificación", "Objective type": "Tipo de objetivo",
    "Complete the mission objectives and reach the extraction point.": "Cumple los objetivos y llega al punto de extracción.",
    "Mission objectives incomplete — press B": "Objetivos incompletos – pulsa B", "Extraction complete": "Extracción completada",
    "Seismic charges": "Cargas sísmicas", "Battery": "Batería", "Night vision goggles": "Gafas de visión nocturna", "9mm ammunition clip": "Cargador de 9 mm",
    "Shotgun cartridges": "Cartuchos de escopeta", "Pulse rifle clip": "Cargador de rifle de pulsos", "Grenades": "Granadas", "Flamethrower fuel": "Combustible de lanzallamas",
    "Flamethower fuel": "Combustible de lanzallamas", "Smartgun ammunition": "Munición de smartgun", "Identity tag": "Placa de identificación", "Hypo pack": "Kit hipodérmico",
    "Hypo Pack": "Kit hipodérmico", "Acid vest": "Chaleco antiácido", "Body suit": "Traje protector", "Medikit": "Botiquín", "MediKit": "Botiquín", "DermPatch": "Parche dérmico",
    "Boots": "Botas", "Protective boots": "Botas protectoras", "Adrenaline": "Adrenalina", "Adreneline burst": "Subidón de adrenalina", "Shoulder lamp": "Linterna de hombro",
    "Shoulder Lamp": "Linterna de hombro", "Night Vision": "Visión nocturna", "Item": "Objeto", "none": "ninguno",
    "Steam valve closed": "Válvula de vapor cerrada", "Flame jet shut down": "Chorro de llamas cortado", "Invalid level action": "Acción no válida",
    "Power or another switch is required": "Hace falta corriente u otro interruptor", "Battery required": "Hace falta una batería", "Panel already activated": "Panel ya activado",
    "Lift requires another switch": "El ascensor necesita otro interruptor", "This level mechanism is not integrated yet": "Este mecanismo aún no funciona",
    "No action linked to this panel": "Este panel no controla nada", "Panel activated": "Panel activado", "Panel inactive": "Panel inactivo", "Door activated": "Puerta abierta",
    "Door powered up": "Puerta con corriente", "Door locked": "Puerta cerrada", "Lift activated": "Ascensor activado",
    "Activate the linked power or battery panel": "Activa el panel de corriente o batería conectado", "Shoulder lamp recharged.": "Linterna de hombro recargada.",
    "No shoulder lamp collected.": "No tienes linterna de hombro.", "Auto Mapper not collected in this level": "No tienes el automapa en este nivel", "No ammo available": "Sin munición",
    "rounds available": "balas", "No pulse rifle grenades": "Sin granadas de rifle de pulsos", "No seismic charges": "Sin cargas sísmicas", "Lethal surface": "Suelo mortal",
    "Molten surface damage": "Daño por metal fundido", "Corrosive surface damage": "Daño por ácido", "Restarted": "Reiniciado", "Resumed gameplay": "Partida reanudada",
    "Achievement unlocked": "Logro desbloqueado", "ALARM": "ALARMA", "Enter: mission assessment": "Intro: informe de misión", "Mission brief": "Informe",
    "Incoming data transfer ...": "Recibiendo datos ...", "Reveal briefing": "Mostrar informe", "Hit Enter to Continue...": "Pulsa Intro para continuar...", "Loading data": "Cargando datos",
    "Game Over": "Fin de la partida", "Health": "Salud", "Armor": "Armadura", "RELOADING": "RECARGANDO", "Live enemies": "Enemigos vivos",
    "TWO QUEENS DOWN - SUPPLIES DROPPED": "DOS REINAS ABATIDAS - SUMINISTROS LANZADOS", "THE QUEEN DESCENDS FROM HER THRONE.": "LA REINA BAJA DE SU TRONO.",
    "THE QUEEN IS AGITATED.": "LA REINA ESTÁ INQUIETA.", "THE QUEEN IS LIVID.": "LA REINA ESTÁ FURIOSA.", "THE QUEEN IS NOT PLEASED.": "LA REINA NO ESTÁ CONTENTA.",
    "Overrun": "Arrollado", "Could not save Survival run history.": "No se pudo guardar el historial.", "LAST LIFE": "ÚLTIMA VIDA", "QUEEN'S REVENGE!": "¡LA VENGANZA DE LA REINA!",
    "LEVEL CLEARED": "NIVEL LIMPIO", "ALL FIVE QUEENS DEFEATED": "LAS CINCO REINAS HAN CAÍDO", "EVERY WAVE SURVIVED": "TODAS LAS OLEADAS SUPERADAS",
    "THE QUEEN IS DEAD": "LA REINA HA MUERTO", "(UNSCORED)": "(SIN PUNTOS)", "Score": "Puntos", "Kills": "Bajas", "Time": "Tiempo", "Accuracy": "Puntería",
    "Once Egg Chambers is clear - every alien, every tag - its exit elevator takes the squad down to the Queen's Lair. A Smartgun waits there. Kill the Queen.":
        "Cuando las Cámaras de huevos estén limpias – cada alien, cada placa –, el ascensor de salida bajará al pelotón a la Guarida de la Reina. Allí espera un smartgun. Mata a la Reina.",
    "QUEEN'S LAIR - TAKE THE SMARTGUN AND LET RIP": "GUARIDA DE LA REINA - COGE EL SMARTGUN Y DISPARA", "CREW ARCHIVES": "ARCHIVOS DE LA TRIPULACIÓN",
    "QUARANTINE LOCKERS": "TAQUILLAS DE CUARENTENA", "RELAY CONTROL": "CONTROL DE RELÉS", "COOLANT MONITORING": "CONTROL DEL REFRIGERANTE", "DEPARTURE LOUNGE": "SALA DE EMBARQUE",
    "SHUTTLE SECURITY": "SEGURIDAD DE LA LANZADERA", "RECOVER ALL ID TAGS FIRST": "PRIMERO RECUPERA TODAS LAS PLACAS", "CLEAR THE DECK FIRST": "PRIMERO LIMPIA LA CUBIERTA",
    "DEFEAT THE QUEEN BEFORE BOARDING": "MATA A LA REINA ANTES DE EMBARCAR", "CREW ID TAG RECOVERED": "PLACA RECUPERADA",
    "RECOVER THIS AREA'S ID TAGS FIRST": "PRIMERO RECUPERA LAS PLACAS DE ESTA ZONA", "CLEAR THIS AREA FIRST": "PRIMERO LIMPIA ESTA ZONA", "REVIVING HANDLER": "REANIMANDO AL DOMADOR",
    "HANDLER": "DOMADOR", "IS BACK ON THEIR FEET": "VUELVE A ESTAR EN PIE", "- ACCESS GRANTED": "- ACCESO PERMITIDO", "ACCESS GRANTED": "ACCESO PERMITIDO",
    "THE QUEEN IS DEAD - EXTRACTION INBOUND": "LA REINA HA MUERTO - LA EXTRACCIÓN ESTÁ EN CAMINO", "EXTERMINATION COMPLETE - SHUTTLE AWAY": "EXTERMINIO COMPLETADO - LA LANZADERA DESPEGA",
    "KILL THE QUEEN": "MATA A LA REINA", "TAKE THE SMARTGUN - THEN KILL THE QUEEN": "COGE EL SMARTGUN - LUEGO MATA A LA REINA",
    "DECK CLEAR - THE EXIT ELEVATOR TO THE QUEEN'S LAIR": "CUBIERTA LIMPIA - AL ASCENSOR DE LA GUARIDA DE LA REINA", "DECK CLEAR - TO THE EXIT ELEVATOR": "CUBIERTA LIMPIA - AL ASCENSOR DE SALIDA",
    "AREA TAGS RECOVERED - ON TO THE ELEVATOR": "PLACAS DE LA ZONA RECUPERADAS - AL ASCENSOR", "(THIS AREA)": "(ESTA ZONA)",
    "FACE THE ELEVATOR WALL, USE: BACK TO": "MIRANDO A LA PARED DEL ASCENSOR, USAR: VOLVER A", "USE: OPEN": "USAR: ABRIR",
    "ID TAG INSIDE: SHOOT THE CRATE OPEN": "PLACA DENTRO: DISPARA A LA CAJA", "ID TAG INSIDE: SHOOT THE LOCKER OPEN": "PLACA DENTRO: DISPARA A LA TAQUILLA",
    "USE: SEARCH BOX": "USAR: REGISTRAR LA CAJA", "USE: SEARCH LOCKER": "USAR: REGISTRAR LA TAQUILLA", "USE: TAKE TAG": "USAR: COGER LA PLACA",
    "DOWN - HOLD USE TO REVIVE": "CAÍDO - MANTÉN USAR PARA REANIMAR", "DEFEAT THE QUEEN": "MATA A LA REINA",
    "Photo mode": "Modo foto", "PHOTO MODE - Press H to hide guides, Enter to capture": "MODO FOTO - H oculta las guías, Intro hace la foto", "Photo saved": "Foto guardada",
    "Could not save screenshot": "No se pudo guardar la captura", "- Paused (click to capture mouse)": "- En pausa (haz clic para capturar el ratón)",
    "REPLAY PAUSED   Space: resume   P: photo mode   Esc: exit": "REPETICIÓN EN PAUSA   Espacio: seguir   P: modo foto   Esc: salir",
    "REPLAY   Space: pause   P: photo mode   Esc: exit": "REPETICIÓN   Espacio: pausa   P: modo foto   Esc: salir",
    "Roll": "Giro", "Speed": "Velocidad", "Filter": "Filtro", "Torch": "Linterna", "Grid": "Cuadrícula", "Off": "No", "Thirds": "Tercios", "Depth of field": "Profundidad de campo",
    "Depth of field: Off": "Profundidad de campo: no", "Focus: centre of frame": "Enfoque: centro", "Capture": "Foto", "Camera Speed": "Velocidad de cámara",
    "Grid: Off": "Cuadrícula: no", "Grid: Rule of Thirds": "Cuadrícula: regla de los tercios", "Grid: Crosshair & Frame": "Cuadrícula: cruz y marco", "Studio Fill Light: ON": "Luz de relleno: SÍ",
    "Studio Fill Light: OFF": "Luz de relleno: NO", "Camera Roll Reset": "Giro de cámara restablecido", "Reset roll": "Restablecer giro", "Normal": "Normal", "Noir (B&W)": "Noir (B/N)",
    "Motion Tracker (Phosphor)": "Detector de movimiento (fósforo)", "Surveillance (CCTV)": "Vigilancia (cámara)", "Hive Amber": "Ámbar de colmena", "Sepia": "Sepia",
    "Predator Tint": "Tono Predator", "Noir": "Noir", "Phosphor": "Fósforo", "CCTV": "Cámara", "Sticks Fly / Look": "Sticks: volar / mirar", "Down / Up": "Abajo / arriba",
    "WASD Fly   Space/C Up/Down   Z/X Roll   R Reset   [ ] Zoom": "WASD volar   Espacio/C arriba/abajo   Z/X giro   R restablecer   [ ] zoom",
    "F Filter   G Grid   L Torch   . Step   , / DOF   Alt Mouse slider": "F filtro   G cuadrícula   L linterna   . paso   , / profundidad   Alt control con ratón",
    "H Hide UI   Enter Capture   Esc Exit": "H ocultar   Intro foto   Esc salir",
    "Acid Skull": "Calavera del ácido", "Crippled Skull": "Calavera del lisiado", "Broken Visor Skull": "Calavera del visor roto", "Gun Malfunction Skull": "Calavera del encasquillado",
    "Exoskeleton Upgrade Skull": "Calavera del exoesqueleto", "Trigger Finger Skull": "Calavera del gatillo fácil", "Electric Boots Skull": "Calavera de las botas eléctricas",
    "Infinite Ammo Skull": "Calavera de munición infinita", "Honey, I Shrunk The Kids Skull": "Calavera «Cariño, he encogido a los niños»", "Rocket Man Skull": "Calavera del hombre cohete",
    "Last Stand Skull": "Calavera de la última resistencia", "No Resupply Skull": "Calavera sin suministros", "Swarm Skull": "Calavera del enjambre",
    "Chain Reaction Skull": "Calavera de la reacción en cadena", "Facehugger Party Skull": "Calavera de la fiesta de facehuggers", "Lucky Dip Skull": "Calavera de la tómbola",
    "Game Over, Man! Skull": "Calavera «¡Se acabó, tío!»",
    "Enemy acid deals twice the damage.": "El ácido enemigo hace el doble de daño.", "Walk and sprint 25% slower.": "Andar y correr un 25 % más lento.",
    "Hides the gameplay HUD.": "Oculta la interfaz de juego.", "Firing uses twice the normal ammo.": "Disparar gasta el doble de munición.",
    "Xenos, the Queen, synths and humans have 25% more health.": "Xenos, la Reina, sintéticos y humanos tienen un 25 % más de salud.",
    "Fire twice as fast.": "Dispara el doble de rápido.", "Walk and sprint twice as fast.": "Anda y corre el doble de rápido.", "Infinite ammo, charges and grenades.": "Munición, cargas y granadas infinitas.",
    "Some enemies look half-size or double-size. Hitboxes stay the same.": "Algunos enemigos parecen la mitad o el doble de grandes. Las zonas de impacto no cambian.",
    "Every gun fires grenades using its own ammo.": "Todas las armas disparan granadas con su munición.", "You have one life for the entire run.": "Una sola vida para toda la partida.",
    "Fixed caches start stocked and never refill. Enemy loot still drops.": "Los alijos empiezan llenos y nunca se rellenan. Los enemigos siguen soltando botín.",
    "25% more Xenos per wave. The active enemy limit stays the same.": "Un 25 % más de xenos por oleada. El límite de enemigos activos no cambia.",
    "Barrels and grenade kills have a 50% chance to trigger a second blast.": "Barriles y granadas tienen un 50 % de probabilidad de provocar otra explosión.",
    "Some Xenos are replaced by facehuggers each wave.": "En cada oleada algunos xenos son facehuggers.",
    "Each wave equips a random weapon you own and gives you ammo for it.": "Cada oleada te equipa un arma tuya al azar y te da munición para ella.",
    "Enemies deal double damage. Scores 20x with Exoskeleton Upgrade.": "Los enemigos hacen el doble de daño. Puntos x20 con la calavera del exoesqueleto.",
    "Hicks would approve...": "Hicks lo aprobaría...", "Relight my Fire...": "Enciende mi fuego...", "10x24mm caseless action.": "10x24 mm sin casquillo.", "Time for Payback!": "¡Hora de la revancha!",
    "This thing is crap!": "¡Este trasto es una basura!", "Eat that!": "¡Toma esto!", "Let it burn!": "¡Que arda!", "Colonial Marines' finest!": "¡Lo mejor de los Marines Coloniales!",
    "There's nothing left of 'em!": "¡No queda nada de ellos!", "Nothing can phase me!": "¡Nada me detiene!", "Tough as old boots!": "¡Duro como una suela!",
    "I'll never get that time back...": "Ese tiempo no volverá...", "Red... or white gloop mist": "Niebla roja... o blanca", "Green mush everywhere!": "¡Papilla verde por todas partes!",
    "Well done you.": "Bien hecho.", "Hold the line!": "¡Aguantad la línea!", "Hive cleaned out.": "Colmena limpia.", "Into the furnace.": "Al horno.", "Forged in acid.": "Forjado en ácido.",
    "Nobody home...": "No hay nadie...", "Scrap the lot of 'em!": "¡Todos al desguace!", "Not a scratch.": "Ni un rasguño.", "Tour of duty.": "Servicio cumplido.",
    "Skull and bones.": "Calavera y huesos.", "Last Marine standing.": "El último marine en pie.", "Better together.": "Mejor juntos.", "Bug stomper.": "Aplastabichos.",
    "Collect the Shotgun in Section 1 Level 1: Entrance": "Consigue la escopeta: sección 1, nivel 1 (Entrada)",
    "Collect the Flamethrower in Section 1 Level 2: Outer Complex": "Consigue el lanzallamas: sección 1, nivel 2 (Complejo exterior)",
    "Collect the Pulse Rifle in Section 1 Level 4: Medical Lab": "Consigue el rifle de pulsos: sección 1, nivel 4 (Laboratorio médico)",
    "Collect the Smartgun in Section 2 Level 4: Leadworks": "Consigue el smartgun: sección 2, nivel 4 (Fundición de plomo)",
    "Kill 50 enemies with the Pistol (resets upon death)": "Mata a 50 enemigos con la pistola (se reinicia al morir)",
    "Kill 100 enemies with the Shotgun (resets upon death)": "Mata a 100 enemigos con la escopeta (se reinicia al morir)",
    "Kill 75 enemies with the Flamethrower (resets upon death)": "Mata a 75 enemigos con el lanzallamas (se reinicia al morir)",
    "Kill 200 enemies with the Pulse Rifle (resets upon death)": "Mata a 200 enemigos con el rifle de pulsos (se reinicia al morir)",
    "Kill 150 enemies with the Smartgun (resets upon death)": "Mata a 150 enemigos con el smartgun (se reinicia al morir)",
    "Reach 400 health or more": "Llega a 400 de salud o más", "Reach 200 armour": "Llega a 200 de armadura",
    "Kill 10 Xenomorph Warriors with the Pistol (resets upon death)": "Mata a 10 guerreros xenomorfos con la pistola (se reinicia al morir)",
    "Kill 15 Company Soldiers, Synthetics or Handlers with the Shotgun (resets upon death)": "Mata a 15 soldados, sintéticos o domadores de la Compañía con la escopeta (se reinicia al morir)",
    "Kill 30 Facehuggers or Chestbursters with the Smartgun (resets upon death)": "Mata a 30 facehuggers o chestbursters con el smartgun (se reinicia al morir)",
    "Finish off an Alien Queen using the Pistol": "Remata a una Reina alien con la pistola",
    "Survive 5 waves in the Colony Hive": "Sobrevive a 5 oleadas en la Colmena de la colonia", "Win the Colony Hive: all 10 waves and the Queen": "Gana en la Colmena de la colonia: 10 oleadas y la Reina",
    "Survive 5 waves in the Foundry Lair": "Sobrevive a 5 oleadas en la Guarida de la fundición", "Win the Foundry Lair: all 10 waves and the Queen": "Gana en la Guarida de la fundición: 10 oleadas y la Reina",
    "Survive 5 waves in the Derelict Lair": "Sobrevive a 5 oleadas en la Guarida del pecio", "Win the Derelict Lair: all 10 waves and the Queen": "Gana en la Guarida del pecio: 10 oleadas y la Reina",
    "Win a Survival arena without losing a life": "Gana una arena sin perder ninguna vida", "Win all three Survival arenas": "Gana las tres arenas",
    "Win a Survival arena with 3 or more score-multiplying skulls on": "Gana una arena con 3 o más calaveras de puntuación",
    "Win a Survival arena with the Last Stand Skull on": "Gana una arena con la calavera de la última resistencia",
    "Win a Survival arena in online co-op (not yet available)": "Gana una arena en cooperativo en línea (aún no disponible)", "Kill 250 enemies in one Survival run": "Mata a 250 enemigos en una partida",
    "Start game": "Empezar", "Load game": "Cargar", "Display credits": "Créditos", "Camera sway": "Balanceo de cámara", "Enter password": "Contraseña",
    "Controller options": "Opciones del mando", "Music volume": "Volumen de la música", "Sound effects volume": "Volumen de los efectos", "Video Mode": "Modo de vídeo",
    "Secrets:": "Secretos:", "Mission:": "Misión:", "Aliens:": "Aliens:", "Game Saved": "Partida guardada", "SELECT CONTROL METHOD": "ELIGE LOS CONTROLES",
    "EXIT GAME": "SALIR DEL JUEGO", "CDDA VOLUME": "VOLUMEN DE MÚSICA", "SFX VOLUME": "VOLUMEN DE EFECTOS", "ARE YOU SURE ?": "¿ESTÁS SEGURO?", "* Loading data *": "* Cargando *",
    "Music": "Música", "SFX": "Efectos", "Quit": "Salir", "Accept": "Aceptar", "Delete": "Borrar", "NO": "NO", "YES": "SÍ", "None": "Ninguno",
}
COUNTED = {
    "NEXT WAVE IN #": "SIGUIENTE OLEADA EN #", "WAVE #/#": "OLEADA #/#", "ENEMIES #": "ENEMIGOS #", "LIVES #": "VIDAS #", "SCORE #": "PUNTOS #",
    "# WAVES, # LIVES": "# OLEADAS, # VIDAS", "# LIVES LEFT": "QUEDAN # VIDAS", "XENOS LEFT #": "XENOS RESTANTES: #", "CREW ID TAGS # / #": "PLACAS DE LA TRIPULACIÓN # / #",
    "Section # Level #": "Sección # nivel #", "Section # - Level #": "Sección # - nivel #", "Section # Supply Drop #": "Sección #, suministros #",
    "# batteries available": "# baterías disponibles", "Batteries #": "Baterías #", "Kills #": "Bajas #", "# Available": "# disponibles", "Ammunition #": "Munición #",
    "Ammunition #   Clips #": "Munición #   Cargadores #", "#/# unlocked": "#/# desbloqueados", "# points": "# puntos", "Mission: #%": "Misión: #%", "Required: #%": "Necesario: #%",
    "Track #": "Pista #", "Wave #": "Oleada #", "# degrees": "# grados", "Slot #": "Ranura #", "Slot # - Empty": "Ranura # - vacía", "Slot # - Level #": "Ranura # - nivel #",
    "Extermination level # saved to slot #": "Nivel de exterminio # guardado en la ranura #",
    "State saved to slot #": "Estado guardado en la ranura #", "State loaded from slot #": "Estado cargado de la ranura #",
}
TITLES = {
    "OPTIONS": "OPCIONES", "GRAPHICS": "GRÁFICOS", "VOLUME": "VOLUMEN", "CONTROLS": "CONTROLES", "CONTROLLER": "MANDO", "CONTROLLER-BINDINGS": "BOTONES DEL MANDO",
    "DIFFICULTY": "DIFICULTAD", "NEW-DIFFICULTY": "DIFICULTAD", "SURVIVAL": "SUPERVIVENCIA", "COOP": "COOPERATIVO", "COOP-LOBBY": "SALA", "COOP-PAUSE": "PAUSA",
    "COOP-SCORES": "PUNTOS", "COOP-RESULTS": "RESULTADOS", "STATS": "ESTADÍSTICAS", "ACHIEVEMENTS": "LOGROS", "UNLOCKED ACHIEVEMENTS": "LOGROS DESBLOQUEADOS",
    "REPLAYS": "REPETICIONES", "COLONY ISOLATION": "EXTERMINIO", "EXTERMINATION LOAD": "CARGAR EXTERMINIO", "EXTERMINATION SAVE": "GUARDAR EXTERMINIO", "LOAD": "CARGAR",
    "SAVE": "GUARDAR", "PASSWORD": "CONTRASEÑA", "CONFIRM": "SALIR", "NEW-CONFIRM": "PARTIDA NUEVA", "RESTART-CONFIRM": "¿REINICIAR?", "CHEATS": "TRUCOS", "CREDITS": "CRÉDITOS",
    "MISSION": "MISIÓN", "MAP": "MAPA", "SURVIVAL RESULTS": "RESULTADOS DE SUPERVIVENCIA", "SURVIVAL-HISTORY": "HISTORIAL DE SUPERVIVENCIA",
    "STATE SAVE": "GUARDAR ESTADO", "STATE LOAD": "CARGAR ESTADO", "PROGRESS NOT SAVED": "SIN GUARDAR",
}

DUMP = """&0Aquí puedes reponer tu arsenal, pero
&0solo podemos mantenernos en el aire
&160 segundos&0: la zona está a punto
&0de autodestruirse.
#
&0Ármate antes de que te saquemos."""
TUNNELS = """&0Hemos detenido los ventiladores un
&0momento. Entra y ármate con el
&0alijo que escondieron los reclusos.
#
&0Calculamos que tienes &160 segundos&0."""
INORGANICS = """&0Hemos detectado más materiales
&0inorgánicos en la nave de hueso.
&0También creemos que es munición.
#
&0Tienes &145 segundos&0 para entrar y
&0abastecerte antes de que te saquemos
&0de esta zona peligrosa."""
BRIEFINGS = {
    "1.1.1": ("Entrada", """&0Despeja la entrada para el equipo de
&0desembarco de los marines: retira
&0las barricadas de cajas y barriles y
&0acaba con los &1xenomorfos&0 que
&0encuentres.
#
&0Los &1barriles&0 están protegidos para
&0el transporte: tu 9 mm no les hará
&0nada. Busca otro modo."""),
    "1.1.2": ("Complejo exterior", """&0Encuentra la sala de distribución
&0principal y activa los tres paneles
&0de control. Así podrás entrar más
&0en la colonia.
#
&0Recoge las &1cargas sísmicas&0: hacen
&0falta para derribar los &1muros
&1provisionales&0."""),
    "1.1.3": ("Depósito de munición 1", DUMP), "1.1.4": ("Depósito de munición 2", DUMP), "1.1.5": ("Depósito de munición 3", DUMP),
    "1.2.2": ("Salas de recreo", """&0La reconquista de la colonia avanza
&0bien. Pero, como temíamos, nuestro
&0personal de &1seguridad&0 está
&0infectado y hay que eliminarlo.
#
&0Enciende &1todas las luces&0, destruye
&0todo lo que viva y retírate para que
&0retiremos los cuerpos y volvamos a
&0ocupar la zona."""),
    "1.3.1": ("Laboratorio médico", """&0Otra zona de la colonia está
&0totalmente infectada.
#
&0Elimina todas las &1formas de vida
&1hostiles&0 para que los marines
&0aseguren la zona y retiren las
&0muestras sospechosas.
#
&0Recoge todas las &1placas&0 para
&0confirmar que nadie se ha llevado
&0muestras sin saberlo nosotros."""),
    "1.4.1": ("Garaje", """&0Antes de la infección, algunos colonos
&0quisieron sacar muestras para su
&0beneficio, supuestamente por encargo
&0de la Compañía.
#
&0Todas las cajas pasaban por el
&0garaje. &1Destruye todas las cajas y
&1su contenido&0 para acabar con este
&0contrabando."""),
    "1.5.4": ("Subnivel atmosférico", """&0Esta sección es el almacén ideal de
&0capullos xenomorfos y el borde de lo
&0que creemos que es el nido de la
&0Reina.
#
&0Se lanzaron &1sintéticos&0 para proteger
&0a los colonos, pero todos los colonos
&0están &1infectados&0. Los &1sintéticos&0
&0siguen de guardia. Elimínalos para
&0llegar a la guarida."""),
    "1.5.5": ("Pasarelas de seguridad", """&0Aquí puedes reponer tu arsenal. El
&0calor del procesador es enorme y
&0puede calar los motores. Solo
&0aguantaremos &130 segundos&0."""),
    "1.6.1": ("Sótano atmosférico", """&0Busca a los colonos que quedan y
&0recupera sus &1placas&0 para medir la
&0rapidez y el alcance de la infección.
#
&0Creemos que estos &1colonos&0 siguen
&0vivos. Registra a fondo la zona en
&0busca de nidos donde los tengan."""),
    "1.6.2": ("Guarida de la Reina", """&0Parece que has encontrado a la
&1Reina&0. Elimínala para que borremos
&0todo rastro de vida y volvamos a
&0poblar la colonia.
#
&0Buena suerte."""),
    "2.1.1": ("Zona de viviendas", """&0La prisión ha caído ante una &1nueva&0
&0cepa de xenomorfos.
#
&0Destruye todo lo que viva y &1busca
&1los alijos de armas&0 de los antiguos
&0reclusos. Que nada te detenga."""),
    "2.1.2": ("Comedor", """&0Esta es una zona de máxima seguridad.
#
&0Todos los presos han desaparecido.
&0Sus &1placas&0 están repartidas por
&0toda la sección.
#
&1Recupera&0 todas las &1placas&0 para
&0evaluar a fondo las capacidades de
&0esta nueva cepa."""),
    "2.1.3": ("Torre de reuniones", """&0Necesitamos acceso a la &1Torre de
&1reuniones central&0. Por la edad de
&0la maquinaria, muchos paneles de las
&0plataformas están lejos de sus
&0mecanismos.
#
&1Baja todos los ascensores&0 y &1abre
&1todas las puertas&0 para dar acceso
&0libre a toda la torre."""),
    "2.2.2": ("Fundición de plomo", """&0Sin mantenimiento, muchas &1tuberías
&1de gas a presión&0 de la fundición
&0se han deteriorado y entrar es muy
&0peligroso.
#
&0Encuentra los paneles que alimentan
&0los &1chorros de llamas&0 y &1corta
&1el gas&0."""),
    "2.4.2": ("Túneles y conductos", TUNNELS), "2.4.3": ("Túneles y conductos", TUNNELS),
    "2.3.1": ("Minería y fundición", """&0Otra vez todo apunta a un plan ilegal
&0para llevar muestras a la Tierra por
&0dinero. Algo totalmente &1contrario&0 a
&0la religión de la prisión.
#
&1Destruye todas las cajas&0 que puedan
&0contener muestras y a cualquier ser
&0que se cruce en tu camino."""),
    "2.3.2": ("Control de hornos", """&0El calor y la presión han reventado
&0tuberías de vapor: la zona es muy
&0peligrosa.
#
&0Entra, encuentra los paneles del
&1vapor&0 y &1ciérralo&0 para que otro
&0equipo pueda entrar sin peligro."""),
    "2.6.2": ("Molde de plomo", """&0Te soltaremos en una zona habitada
&0por una &1cepa canina&0 de xenomorfos.
&0Es muy peligrosa y ha frustrado
&0todos los intentos de asegurarla.
#
&0Entra y &1abre todas las zonas&0
&0abriendo &1todas las puertas desde los
&1paneles&0 de la sala principal.
#"""),
    "2.6.3": ("Guarida de la Reina", """&0Hemos localizado a la Reina. Hay que
&0acabar con ella si queremos rehacer
&0la prisión para otros presos.
#
&1Destrúyela&0 a ella y a &1su prole&0
&0para que limpiemos todo rastro de
&0esa cosa."""),
    "3.1.1": ("Túneles", """&0Creemos que la infección salió de
&0esta &1nave de hueso&0 abandonada.
&0Hay que explorarla para hallar el
&0origen de los xenomorfos en este
&0planeta.
#
&0Usa los &1ascensores&0 biomecánicos y
&0abre camino hasta la cámara del
&0piloto."""),
    "3.2.1": ("Cámara del piloto", """&0Desde estas cámaras se llega a toda
&0la nave de hueso. Encuentra la
&1esclusa activa&0 para avanzar.
#
&0Desde este punto central, asegura
&0cada sección para que nuestros
&0equipos puedan entrar."""),
    "3.3.1": ("Cañones y catacumbas", """&0En un intento anterior de controlar
&0esta zona, escaparon cepas &1caninas&0
&0de xenomorfos.
#
&0Busca las guaridas ocultas donde se
&0esconden y &1destruye a esos
&1xenomorfos&0."""),
    "3.2.2": ("Cámara del piloto", """&0Bien hecho. Has vuelto al centro de
&0la nave y has abierto &1otra esclusa&0.
#
&0No te entretengas. Quedan zonas por
&0asegurar y el tiempo apremia."""),
    "3.5.1": ("Secretos", """&0El último equipo de desembarco fue
&0capturado e infectado. Encuéntralos
&0y mátalos para que no engendren a
&0más de los suyos.
#
&0Recoge sus &1placas&0 como prueba de
&0que cada uno ha sido &1eliminado&0."""),
    "3.5.2": ("Inorgánicos 1", """&0Hemos detectado materiales
&0inorgánicos junto a una zona de
&0xenomorfos adultos. Creemos que es
&0munición.
#
&0Tienes &145 segundos&0 para entrar y
&0abastecerte antes de que te saquemos."""),
    "3.2.3": ("Cámara del piloto", """&0Vuelves a la &1cámara principal&0 de
&0la nave. Tu esfuerzo ha abierto otra
&0sección que podemos asegurar.
#
&0Por desgracia, has dejado entrar a
&0algunos &1xenomorfos&0. Mejor
&1acabar con ellos&0 antes de seguir."""),
    "3.7.1": ("Montacargas", """&0Se pusieron &1sintéticos&0 aquí para
&1disuadir&0 a los &1contrabandistas&0 de
&0muestras. Ya no podemos retirarlos y
&0matan nada más verte.
#
&0Según nuestros datos, la Compañía
&0puede permitirse perder a estos...
&0empleados. &1Elimínalos&0 para abrir
&0la zona."""),
    "3.5.3": ("Inorgánicos 2", INORGANICS),
    "3.2.4": ("Cámara del piloto", """&0Vuelves a la cámara principal de la
&0nave. Se ha abierto otra sección. Por
&0el número de guerreros, debes de
&0estar muy dentro de la nave de hueso."""),
    "3.8.1": ("Cámaras de huevos", """&0Creemos que estás &1cerca&0 del criadero
&1central&0, con huevos suficientes para
&0infectar cualquier colonia.
#
&1Destruye&0 todos los &1huevos&0 por el
&0futuro de quien visite este lugar
&0desolado."""),
    "3.2.5": ("Cámara del piloto", """&0Te acercas a las últimas secciones de
&0la &1nave de hueso&0. Cuidado: según
&0nuestros datos, una &1Reina&0 está
&0construyendo un nido.
#
&1Limpia la cámara principal&0 de toda
&0amenaza para que recojamos al
&0piloto muerto."""),
    "3.9.1": ("Guarida de la Reina", """&0Llega la última tarea.
#
&0Todo acaba donde empezó.
#
&0&1Tienes&0 que lograrlo.
#"""),
}

if __name__ == "__main__":
    write_pack("es", "Español", UI, LEVELS, ARENAS, DIFFICULTIES, COUNTED, TITLES, BRIEFINGS,
               "Completa la sección {section}, nivel {level}: {name}",
               "Completa la sección {section}, nivel {level} ({name}) al 100 %: bajas, secretos y objetivos",
               "Completa la sección {section}, nivel {level} ({name}) en dificultad «{difficulty}»",
               "Encuentra y completa la sección {section}, suministros {level}: {name}", "Spanish")

/**
 *    Name:        state_layout.h
 *    Description: what is recorded of the game's state at each picture: its variables, tables and objects
 *    Version:     0.2.0
 *    Created:     30-11-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    The one description of the state. state_record.c includes it (several times, each with its own
 *    macros) and tools/record_state.py reads it as text, so whoever reads the state from somewhere else,
 *    as xemu's memory, takes the same words from the same places. A recording carries these rows as text:
 *    two recordings made with different rows are never compared.
 *
 *    Each row is on a line of its own, with one space or more after each comma, and the comment after it
 *    says which functions of the C show what it is. The names are symbols.txt's, but a name alone was
 *    never enough for a row: each was looked up where the C writes it or reads it.
 *
 *    VALUE(name, address, kind, count, within)
 *                  a variable, or an array of them. 'within' is the address of the word that says how many
 *                  of the array are in use, or 0; the others are recorded as 0.
 *    TABLE(name, how, address, stride, count, alive, at)
 *                  a table of records. FIXED: it is at 'address' and has 'count' of them. POINTED: the word
 *                  at 'address' points at it (0: there is none yet), and the one at 'count' says how many.
 *                  A record is there when its word at 'at' is not 0 (NONZERO), when that word is not -1 and
 *                  some word of the record is not 0 (NOT_FREE: until the game sets the table up, as it
 *                  starts, it is all 0 and none is there), or when any of its words is not 0 (ANY_WORD). Its
 *                  key is its number in the table.
 *    OBJECTS(name, family, size, state)
 *                  the living objects of a family, in the order of each type's ring: of the types of the
 *                  TYPES rows after it, with objects of 'size' bytes or more, and only while in a state
 *                  from 'state' up (0: in any, none too, which is 0x7FFF). Their key is their handle. Family
 *                  0 is the GameObjectEntry before each object of the families the other rows name.
 *    TYPES(first, last)
 *    FIELD(name, through, offset, kind, count, when)
 *                  words of the record above. DIRECT: from its start. With an offset in 'through', from
 *                  where the pointer at that offset points; 0 for all of them while it is 0. 'when':
 *                  ALWAYS; WITHIN(at) and WITHIN16(at), the first ones alone, as many as the word or the
 *                  16 bits at 'at' say; OVER(at, n) and EQUAL(at, n), only while the word at 'at' is more
 *                  than n, or n. The others are recorded as 0: they are memory nothing has set, or that
 *                  an object before in the same place left.
 *
 *    Kinds: S32, U32, FLAGS (bits), F32 (its exact bits), HANDLE (an object's: serial, family, type and
 *    index, never an address), and S16, which becomes a whole word with its sign.
 *
 *    Besides these rows, every type of every family gives a record called Census: its family and number
 *    as the key, the serial its last handle got and how many objects it has. It says that an object of a
 *    type with no row here was made, or is gone, and nothing more of it. And every picture has its
 *    number, its session and vcGameTime.
 *
 *    Left out, and why:
 *    - Addresses, of data or of code. Data: an entity's spec, gun_spec and launcher_spec, a weapon's
 *      weapon_spec and ammo, a missile's spec, a veritech's model_constants and mode_record, an AI's
 *      group (no level has groups that work: group_mode is 0 in all). Code: an entity's move,
 *      move_effects, aim, fire and special_action, a player's read_pad, an AI's five functions, and an
 *      entry's update and state_machine. What they follow from is recorded: the type, the state, the
 *      pack, the controls.
 *    - The engine's own objects (vcObject): an entity's model, a weapon's model, a warhead's pieces, a
 *      message's portrait, the level in play, the sounds. Their numbers follow everything the engine
 *      makes, sounds and pictures of menus too, and are not the game's state.
 *    - What is worked out from the rest each time: an entity's forward vector (+0x200) and the point it is
 *      aimed at (+0xB8, +0xC4), its row in the table of pairs (+0x21C) and that table.
 *    - What only shows: effects (an entity's damage_effects, a veritech's thrusts and contrails), the
 *      player's camera (PlayerView) and HUD, the texts of the screens. Every picture is compared too. An
 *      effect made or gone changes the Census.
 *    - Memory nothing sets when the object is made, where nothing says whether it has been set since: an
 *      entity's damage_effects, a veritech's transform_time, transform_pitch_step, sniper_turn_step,
 *      sniper_turn_target, pack_drop_wait, mode_after_pack and saved_forward. Where a word says so, the row
 *      has it (an entity's lock_targets, a missile's place, a player's sniper view).
 *    - What each type of enemy has of its own after its Entity (0x268 bytes on): its weapons' handles (each
 *      weapon is recorded with its owner), its effects and, in a few, timers of its own that nobody has
 *      named. The same of each type of weapon after its Weapon, trigger after its Trigger and action after
 *      its Action. A difference there shows once it changes a recorded word.
 *    - The families with nothing but the Census: effects, structures, items, components, steerings, nodes,
 *      screens and their elements.
 *    - The C runtime's own random numbers: the game seeds them, and its code has no rand().
 */

/* ── The game's variables ──────────────────────────────────── */

VALUE(GameObjectTime, 0x001E578C, U32, 1, 0)            /* GameObjectsUpdate: the time it brought them up to */
VALUE(TimedEventsTime, 0x001E5788, U32, 1, 0)           /* EntityAIPoolUpdate, TimedEventsSetTime */
VALUE(vcRandomSeed, 0x001B9A34, U32, 1, 0)              /* vcRandom, vcRandomReset */
VALUE(vcRandomCount, 0x0023A47C, U32, 1, 0)             /* vcRandom counts its draws; vcRandomReset clears it */
VALUE(vcRandomCosmeticSeed, 0x001B9A38, U32, 1, 0)      /* vcRandomCosmetic, vcRandomReset */
VALUE(vcRandomCosmeticCount, 0x0023A480, U32, 1, 0)     /* vcRandomCosmetic: never cleared */
VALUE(GameLoopPendingTicks, 0x0023A484, S32, 1, 0)      /* GameLoopRun, GameLoopSetPendingTicks (a cinema skipped) */
VALUE(GameLoopMaxTicksPerFrame, 0x001B9A30, S32, 1, 0)  /* GameLoopRun, GameLoopSetMaxTicksPerFrame */
VALUE(GameLoopExit, 0x0023A488, S32, 1, 0)              /* GameLoopRun ends by it */
VALUE(GameLoopTickFraction, 0x0023A490, F32, 1, 0)      /* GameLoopRun: how far the picture is between two ticks */

VALUE(LevelCurrent, 0x001E639C, S32, 1, 0)              /* LevelSetCurrent, LevelGetCurrent */
VALUE(GameplayLevelOn, 0x001E64EC, S32, 1, 0)           /* GameplayLevelIsOn: GameRun starts the level by it */
VALUE(GameMode, 0x0020F1FC, S32, 1, 0)                  /* GameModeGet: EntityTakeDamage asks for 2 */
VALUE(Difficulty, 0x001AEC80, S32, 1, 0)                /* EntityTakeDamage, AIRollSkillChance, DifficultyScreenUpdate */
VALUE(Cheats, 0x001EA5EC, FLAGS, 1, 0)                  /* CheatIsOn */
VALUE(LevelGravity, 0x001B7708, F32, 1, 0)              /* LevelGravityGet: MissileIntegrateDrift */
VALUE(PlayerCount, 0x001BC990, S32, 1, 0)               /* PlayerCreateFromFile adds one, gcLevel_Load clears it */
VALUE(Players, 0x001BC980, HANDLE, 2, 0)                /* PlayerCreateFromFile; GameSessionRun clears them */
VALUE(PlayerPorts, 0x001AECA0, S32, 2, 0)               /* GameUpdate: whose pad is asked for */
VALUE(PlayerChosenEntityTypes, 0x001B13F0, S32, 2, 0)   /* PlayerSetupUnit, PlayerRespawnUnit */
VALUE(PlayerControlsOn, 0x001AECA8, S32, 1, 0)          /* PlayerControlsOnSet */
VALUE(PlayerGuardianSpeedUpTime, 0x001EB404, U32, 1, 0) /* PlayerGuardianControls */
VALUE(GameRootScreen, 0x001E61E0, HANDLE, 1, 0)         /* GameRun, GameFrameUpdate */
VALUE(GamePaused, 0x001E628C, S32, 1, 0)                /* GameSetPaused, GameIsPaused */
VALUE(GamePausedPort, 0x001E6290, S32, 1, 0)            /* GameSetPaused */
VALUE(GamePauseScreen, 0x001E61EC, HANDLE, 1, 0)        /* GameSetPaused makes it, GameUpdate destroys it */
VALUE(CinemaPlaying, 0x001BC760, HANDLE, 1, 0)          /* CinemaNodeBegin, CinemaNodeEnd, GameUpdate */
VALUE(CinemaSkipping, 0x001BC470, S32, 1, 0)            /* CinemaSkipSet, GameSessionCheckEnd */
VALUE(HUDVisible, 0x001B09B0, S32, 1, 0)                /* GameSessionRun sets it, HUDScreenDraw reads it */

VALUE(PlayerShotsFired, 0x001E6834, S32, 2, 0)          /* WeaponFire adds, VersusScoresReset clears; with one player, [1]
                                                           counts all that no player controls (its 0 is Players[1]'s) */
VALUE(PlayerShotsHit, 0x001E682C, S32, 2, 0)            /* PlayerHitsAdd (EntityTakeDamage) */
VALUE(PlayerMissilesFired, 0x001E6824, S32, 2, 0)       /* WeaponFireMissiles */
VALUE(PlayerMissilesHit, 0x001E681C, S32, 2, 0)         /* PlayerHitsAdd */
VALUE(MissilesAlive, 0x001EEDB0, S32, 1, 0)             /* MemoryPoolReserve, Missile_DestroySceneObject */

VALUE(MissionEndTimerOn, 0x001E62F0, S32, 1, 0)         /* MissionEndTimerStart, MissionEndTimerUpdate */
VALUE(MissionEnding, 0x001E62F4, S32, 1, 0)             /* MissionEndStart does nothing twice by it */
VALUE(MissionEndTime, 0x001E62F8, U32, 1, 0)            /* MissionEndTimerStart, MissionEndTimerUpdate */
VALUE(MissionPlayerAlive, 0x001E62FC, S32, 1, 0)        /* MissionStatusFlagsRefresh */
VALUE(MissionRequiredDone, 0x001E6300, S32, 1, 0)       /* MissionStatusFlagsRefresh */
VALUE(MissionOptionalDone, 0x001E6304, S32, 1, 0)       /* MissionStatusFlagsRefresh */
VALUE(MissionCompleted, 0x001E6308, S32, 1, 0)          /* CompleteObjectiveActionFinishObjective, GameSessionRun */
VALUE(MissionEndScreenUp, 0x001E6310, S32, 1, 0)        /* MissionEndTimerUpdate */
VALUE(MissionEndChecksFailure, 0x001E6314, S32, 1, 0)   /* MissionEndTimerStart sets it, MissionEndTimerUpdate reads it */
VALUE(MissionTime, 0x001BC494, U32, 1, 0)               /* GameSessionRun: vcGameTime as the session ended */
VALUE(VersusWinner, 0x001AEC8C, S32, 1, 0)              /* GameSessionRun clears it to -1, VersusCheckMatchEnd */
VALUE(VersusKillLimit, 0x001AEC88, S32, 1, 0)           /* EntityTakeDamage, VersusCheckMatchEnd */
VALUE(VersusDoubleDamageOn, 0x001BC6C0, S32, 1, 0)      /* EntityTakeDamage doubles the damage by it */
VALUE(VersusSurprisePlayer, 0x001E6818, S32, 1, 0)      /* EntityTakeDamage, VersusScoresReset */
VALUE(ObjectiveCount, 0x001E6800, S32, 1, 0)            /* ObjectiveEntrySet adds, ObjectiveListReset clears */
VALUE(ObjectiveTargetOn, 0x001E6804, S32, 1, 0)         /* ObjectiveSetTargetPosition */
VALUE(ObjectiveTargetPosition, 0x001E6808, F32, 3, 0)   /* ObjectiveSetTargetPosition, ObjectiveGetTargetPosition */
VALUE(ObjectiveTargetObject, 0x001E6814, HANDLE, 1, 0)  /* ObjectiveSetTargetPosition */
VALUE(StatsCount, 0x001EA640, S32, 1, 0)                /* StatsInit */

VALUE(AIChannelMask, 0x002B5D68, FLAGS, 1, 0)           /* AIChannelActionSetEnabled, AIUpdate, AIRunRule */
VALUE(AIEnemyTeamCount, 0x001E5FBC, S32, 1, 0)          /* EntityAIPoolUpdate counts them each tick */
VALUE(AIsUpdatedThisTick, 0x001E5FB8, S32, 1, 0)        /* EntityAIPoolUpdate, AIUpdateDistances */
VALUE(AIBehaviourInstanceCount, 0x001EA620, S32, 1, 0)  /* AIBehaviourInstanceAllocate and Release */
VALUE(TargetListRebuildRequested, 0x001E5FC0, U32, 1, 0) /* TargetListRequestRebuild, EntityAIPoolUpdate */
VALUE(TargetListPositiveCount, 0x001E6BD0, S32, 1, 0)   /* TargetListBuild */
VALUE(TargetListPositive, 0x001E6BD8, HANDLE, 30, 0x001E6BD0) /* TargetListBuild, TeamCountWithinRadius */
VALUE(TargetListNegativeCount, 0x001E6C50, S32, 1, 0)   /* TargetListBuild */
VALUE(TargetListNegative, 0x001E6C58, HANDLE, 30, 0x001E6C50) /* TargetListBuild, TeamCountWithinRadius */

/* ── The mission's tables ──────────────────────────────────── */

TABLE(Objective, FIXED, 0x001E6500, 0x18, 32, NONZERO, 0x00) /* ObjectiveListReset, ObjectiveEntrySet, ObjectiveEntrySetOnce */
FIELD(text, DIRECT, 0x04, S32, 1, ALWAYS)               /* ObjectiveEntrySet */
FIELD(detail_text, DIRECT, 0x08, S32, 1, ALWAYS)        /* ObjectiveEntrySet; the objectives' screen draws it */
FIELD(has_result, DIRECT, 0x0C, U32, 1, ALWAYS)         /* ObjectiveEntrySet clears it, ObjectiveEntrySetOnce sets it */
FIELD(result, DIRECT, 0x10, S32, 1, ALWAYS)             /* the same two; MissionStatusFlagsRefresh reads it */
FIELD(required, DIRECT, 0x14, U32, 1, ALWAYS)           /* ObjectiveEntrySet, MissionStatusFlagsRefresh */

TABLE(MissionTimer, FIXED, 0x001E5838, 0x18, 80, ANY_WORD, 0x00) /* TimerTableReset clears it whole */
FIELD(allocated, DIRECT, 0x00, U32, 1, ALWAYS)          /* TimerSlotAllocate */
FIELD(running, DIRECT, 0x04, U32, 1, ALWAYS)            /* TimerStart, TimerStop, TimerUpdate */
FIELD(updated_at, DIRECT, 0x08, U32, 1, ALWAYS)         /* TimerStart, TimerUpdate */
FIELD(value, DIRECT, 0x0C, S32, 1, ALWAYS)              /* TimerStart, TimerUpdate; OnTimeTrigger_Update reads it */
FIELD(rate, DIRECT, 0x10, S32, 1, ALWAYS)               /* TimerStart, TimerUpdate */
FIELD(shown, DIRECT, 0x14, U32, 1, ALWAYS)              /* TimerStart, TimerUpdate */

TABLE(MissionMessage, FIXED, 0x001BCC00, 0x118, 24, NONZERO, 0x00) /* MissionMessageShow, MissionMessageQueueUpdate */
FIELD(text, DIRECT, 0x00, S32, 1, ALWAYS)               /* both: 0 for a free record */
FIELD(show_time, DIRECT, 0x04, U32, 1, ALWAYS)          /* both */
FIELD(urgent, DIRECT, 0x08, U32, 1, ALWAYS)             /* both */
FIELD(queued_at, DIRECT, 0x0C, U32, 1, ALWAYS)          /* both */

TABLE(StatEntry, POINTED, 0x001EA638, 0x0C, 0x001EA640, NOT_FREE, 0x00) /* StatsInit: malloc, -1 in each */
FIELD(sum, DIRECT, 0x04, F32, 1, ALWAYS)                /* StatsAccumulateValue, StatsSetValue */
FIELD(count, DIRECT, 0x08, S32, 1, ALWAYS)              /* the same; EntityTakeDamage counts a kill at 10 and the type */

/* ── The AI ────────────────────────────────────────────────── */

/* EntityAIInit sets every one of its fields, EntityAICopy copies them over the free record, PoolAllocateSlot
   its number; EntityAIPoolReleaseCurrent frees it. */
TABLE(EntityAI, FIXED, 0x002AEB60, 0x300, 38, NOT_FREE, 0x4C)
FIELD(flags, DIRECT, 0x000, FLAGS, 1, ALWAYS)           /* AIUpdate, AIUpdateDistances, EntitySetAIEnabled */
FIELD(state_flags, DIRECT, 0x004, FLAGS, 1, ALWAYS)     /* AIRequestState, AIChangeState, AIRestartTimers */
FIELD(target_flags, DIRECT, 0x008, FLAGS, 1, ALWAYS)    /* AITakeAssignedTarget, AIUpdateDistances */
FIELD(move_flags, DIRECT, 0x018, FLAGS, 1, ALWAYS)      /* AIUpdate clears it, EntityStartMoveToPoint */
FIELD(turn_flags, DIRECT, 0x01C, FLAGS, 1, ALWAYS)      /* AIUpdate, EntityReplaceTurnToTargetSteering */
FIELD(channels, DIRECT, 0x020, FLAGS, 1, ALWAYS)        /* AIUpdate, AIRunRule against AIChannelMask */
FIELD(attention_radius, DIRECT, 0x024, S32, 1, ALWAYS)  /* AISetTheme, AIInitialize, EntityFindBestTarget */
FIELD(battle_range, DIRECT, 0x028, S32, 1, ALWAYS)      /* AISetTheme, AIConditionWithinBattleRange */
FIELD(group_limit, DIRECT, 0x02C, S32, 1, ALWAYS)       /* AISetTheme, AIGroupRefreshNearby */
FIELD(skill, DIRECT, 0x034, S32, 1, ALWAYS)             /* AIInitialize, AISetTheme, MissileUpdateWarheads */
FIELD(skill_tier, DIRECT, 0x038, S32, 1, ALWAYS)        /* EntityAISetTypeIndex, AISetTheme */
FIELD(behaviour, DIRECT, 0x03C, S32, 1, ALWAYS)         /* AISetTheme, AIResetBehaviour */
FIELD(kind, DIRECT, 0x040, S32, 1, ALWAYS)              /* AIInitialize: 2 takes the other functions */
FIELD(owner, DIRECT, 0x044, HANDLE, 1, ALWAYS)          /* EntityReadFromFile, EntityAIPoolUpdate */
FIELD(detail, DIRECT, 0x050, S32, 1, ALWAYS)            /* AIUpdateDistances, AIRunRule */
FIELD(destination_distance, DIRECT, 0x054, F32, 1, ALWAYS) /* AIUpdateDistances, AIConditionDestinationDistanceUnder */
FIELD(destination, DIRECT, 0x058, F32, 3, ALWAYS)       /* EntityAICopy, AIUpdateDistances */
FIELD(move_destination, DIRECT, 0x064, F32, 3, ALWAYS)  /* EntitySetMoveDestination */
FIELD(assigned_target, DIRECT, 0x070, HANDLE, 1, ALWAYS) /* EntityReadFromFile, AIInitialize, AITakeAssignedTarget */
FIELD(assigned_target_position, DIRECT, 0x074, F32, 3, ALWAYS) /* AIUpdateDistances */
FIELD(assigned_target_distance, DIRECT, 0x080, F32, 1, ALWAYS) /* AIUpdateDistances, EntityApplyDamageWithCounter */
FIELD(target_type, DIRECT, 0x084, S32, 1, ALWAYS)       /* EntityReadFromFile, AITakeAssignedTarget */
FIELD(push, DIRECT, 0x088, F32, 3, ALWAYS)              /* AIInitialize clears it, AIGroupSpreadMembers */
FIELD(timers_start, DIRECT, 0x094, U32, 1, ALWAYS)      /* AIRestartTimers: vcGameTime */
FIELD(timer, DIRECT, 0x098, U32, 1, ALWAYS)             /* AIRestartTimers, AIConditionTimerElapsed */
FIELD(second_timer, DIRECT, 0x09C, U32, 1, ALWAYS)      /* AIRestartTimers, AIConditionSecondTimerElapsed */
FIELD(origin_distance, DIRECT, 0x0A0, F32, 1, ALWAYS)   /* AIUpdateDistances, AIConditionWithinOriginRange */
FIELD(activity_radius, DIRECT, 0x0A4, F32, 1, ALWAYS)   /* AISetTheme, AIConditionWithinOriginRange */
FIELD(origin, DIRECT, 0x0A8, F32, 3, ALWAYS)            /* AIInitialize: its entity's position */
FIELD(player_distance, DIRECT, 0x0B4, F32, 1, ALWAYS)   /* AIUpdateDistances */
FIELD(target_distance, DIRECT, 0x0B8, F32, 1, ALWAYS)   /* AIUpdateDistances, AIConditionTargetInRange */
FIELD(target, DIRECT, 0x0BC, HANDLE, 1, ALWAYS)         /* AIUpdateDistances, ObjectGetFallbackHandle, AIActionDropTarget */
FIELD(facing_target, DIRECT, 0x0C0, HANDLE, 1, ALWAYS)  /* EntityAssignTarget */
FIELD(last_hostile, DIRECT, 0x0C4, HANDLE, 1, ALWAYS)   /* EntityEngageTarget, AITakeLinkedTarget */
FIELD(path, DIRECT, 0x0C8, HANDLE, 1, ALWAYS)           /* EntityReadFromFile: GameObjectLoad's; GameObjectSetTarget */
FIELD(path_node, DIRECT, 0x0CC, S32, 1, ALWAYS)         /* GameObjectSetTarget, GameObjectSetAttachmentSlotIndex */
FIELD(previous_path, DIRECT, 0x0D0, HANDLE, 1, ALWAYS)  /* GameObjectDetachAttachment */
FIELD(left_path, DIRECT, 0x0D4, HANDLE, 1, ALWAYS)      /* AIChangeState */
FIELD(route_nodes, DIRECT, 0x0E4, S32, 100, WITHIN(0x274)) /* GameObjectSetTarget clears the count, EntityStepAlongPath */
FIELD(route_count, DIRECT, 0x274, S32, 1, ALWAYS)       /* GameObjectSetTarget, EntityStepAlongPath */
FIELD(route_index, DIRECT, 0x278, S32, 1, ALWAYS)       /* GameObjectSetTarget, EntityStepAlongPath */
FIELD(route_cost, DIRECT, 0x27C, F32, 1, ALWAYS)        /* GameObjectSetTarget, PathFindRouteCopyToEntity */
FIELD(route_found, DIRECT, 0x280, U32, 1, ALWAYS)       /* GameObjectSetTarget, PathFindNodeRoute */
FIELD(behaviour_instance, DIRECT, 0x284, S32, 1, ALWAYS) /* AIBehaviourInstanceAllocate and Release */
FIELD(team, DIRECT, 0x298, S32, 1, ALWAYS)              /* GameObjectSetRegistryIndex: its entity's side */
FIELD(transform, DIRECT, 0x29C, S32, 1, ALWAYS)         /* AIInitialize sends it */
FIELD(start_mode, DIRECT, 0x2A0, S32, 1, ALWAYS)        /* AIInitialize sends it */
FIELD(role, DIRECT, 0x2A8, S32, 1, ALWAYS)              /* EntityAIInit, EntityAICopy */
FIELD(group_mode, DIRECT, 0x2AC, S32, 1, ALWAYS)        /* AISetTheme, AIGroupCreate */
FIELD(group_spacing, DIRECT, 0x2B0, S32, 1, ALWAYS)     /* AISetTheme, AIGroupCreate */
FIELD(formation, DIRECT, 0x2B4, S32, 1, ALWAYS)         /* AISetTheme, AIGroupSetFormation */
FIELD(formation_time, DIRECT, 0x2B8, U32, 1, ALWAYS)    /* EntityAIInit, EntityAICopy */
FIELD(figure_point, DIRECT, 0x2C0, S32, 1, ALWAYS)      /* ObjectIncrementSlotCounterAndCheckValid */
FIELD(figure_slot, DIRECT, 0x2C4, S32, 1, ALWAYS)       /* EntityAISetSlot */
FIELD(figure_kind, DIRECT, 0x2C8, S32, 1, ALWAYS)       /* EntityAISetSlot */
FIELD(detection, DIRECT, 0x2CC, S32, 1, ALWAYS)         /* EntityUpdateTargetDetection, CallbackTableInvokeNext */
FIELD(detection_step, DIRECT, 0x2D0, S32, 1, ALWAYS)    /* the same two */
FIELD(theme, DIRECT, 0x2DC, S32, 1, ALWAYS)             /* EntityReadFromFile, AISetTheme */
FIELD(group_refresh, DIRECT, 0x2E0, S32, 1, ALWAYS)     /* EntityReadFromFile, AIGroupRefresh */
FIELD(group_id, DIRECT, 0x2E4, S32, 1, ALWAYS)          /* EntityReadFromFile, AIGroupRefreshByGroupId */
FIELD(engage_wait, DIRECT, 0x2EC, S32, 1, ALWAYS)       /* EntityApplyDamageWithCounter */
FIELD(next_update, DIRECT, 0x2F0, U32, 1, ALWAYS)       /* EntityUpdate */
FIELD(update_stagger, DIRECT, 0x2F4, S32, 1, ALWAYS)    /* PoolAllocateSlot, EntityUpdate */
FIELD(player_radius, DIRECT, 0x2F8, S32, 1, ALWAYS)     /* AIInitialize */
FIELD(aim_scatter, DIRECT, 0x2FC, F32, 1, ALWAYS)       /* AISetAimScatterFromSkill, WeaponComputeInterceptAimPoint */

/* AIBehaviourInstanceAllocate clears the record and takes it; its key is EntityAI's behaviour_instance */
TABLE(AIBehaviour, FIXED, 0x002A87C0, 0xB8, 38, NONZERO, 0xB4)
FIELD(state, DIRECT, 0x00, S32, 1, ALWAYS)              /* AIChangeState, AIGetStateCategory */
FIELD(next_state, DIRECT, 0x04, S32, 1, ALWAYS)         /* AIRequestState */
FIELD(previous_state, DIRECT, 0x08, S32, 1, ALWAYS)     /* AIGetPreviousState */
FIELD(activity, DIRECT, 0x0C, S32, 1, ALWAYS)           /* AISetActivity */
FIELD(number, DIRECT, 0x10, S32, 1, ALWAYS)             /* AIBehaviourCopy (AIResetBehaviour): the one it is a copy of */

/* What each AI's next turns wait for: 38 rows of 50, its key the row times 50 and the place in it */
TABLE(TimedEvent, FIXED, 0x001D6A08, 0x20, 1900, NONZERO, 0x1C) /* TimedEventAdd, TimedEventRemove */
FIELD(sender, DIRECT, 0x00, HANDLE, 1, ALWAYS)          /* TimedEventCopy copies all of them */
FIELD(target, DIRECT, 0x04, HANDLE, 1, ALWAYS)          /* TimedEventsDeliverDueTo */
FIELD(due_time, DIRECT, 0x08, U32, 1, ALWAYS)           /* SlotPoolFindReadySlot against TimedEventsTime */
FIELD(category, DIRECT, 0x0C, U32, 1, ALWAYS)           /* TimedEventRemoveMatching */
FIELD(delivered, DIRECT, 0x14, U32, 1, ALWAYS)          /* TimedEventDeliver */
FIELD(row, DIRECT, 0x18, S32, 1, ALWAYS)                /* TimedEventDeliver, TimedEventDeliverNow */
FIELD(kind, 0x10, 0x00, U32, 1, ALWAYS)                 /* its EventData, EntryPoolClearEntry clears it whole: AIOnEvent */
FIELD(value, 0x10, 0x14, U32, 1, ALWAYS)                /* AIOnEvent: the state, or the noticed object's handle */
FIELD(rule, 0x10, 0x18, S32, 1, ALWAYS)                 /* AIOnEvent: the rule's place in the state */

/* ── The objects ───────────────────────────────────────────── */

OBJECTS(GameObjectEntry, 0, 0x1C, 0)                    /* GameObjectCreate sets all of it */
FIELD(state, DIRECT, 0x0C, S16, 1, ALWAYS)              /* GameObjectChangeState, GameObjectDeliver */
FIELD(next_state, DIRECT, 0x0E, S16, 1, ALWAYS)         /* GameObjectChangeState */
FIELD(flags, DIRECT, 0x10, FLAGS, 1, ALWAYS)            /* GameObjectsUpdate, GameObjectSetFlags */
FIELD(timer, DIRECT, 0x18, S32, 1, ALWAYS)              /* GameObjectsUpdate counts it down */

/* PlayerStateMachineInit sets them, but for the ones whose row says otherwise */
OBJECTS(Player, 1, 0x40C, 0)
TYPES(0, 0)
FIELD(entity, DIRECT, 0x044, HANDLE, 1, ALWAYS)         /* EntityTakeDamage, AIUpdateDistances */
FIELD(controls, DIRECT, 0x048, S32, 1, ALWAYS)          /* PlayerSetControls: 0, 1, 3, 4, 5 and 6 to 8 */
FIELD(pad, DIRECT, 0x04C, S32, 1, ALWAYS)               /* Player_Load, PlayerControlsReadButtons */
FIELD(lock_stick_held, DIRECT, 0x3A4, U32, 1, ALWAYS)   /* PlayerControlsReadButtons */
FIELD(lock_stick_time, DIRECT, 0x3A8, U32, 1, OVER(0x3A4, 0)) /* PlayerControlsReadButtons sets it with the one before */
FIELD(no_unit_time, DIRECT, 0x3B4, U32, 1, ALWAYS)      /* PlayerIdleControls: vcGameTime */
FIELD(respawn_flag_until, DIRECT, 0x3B8, U32, 1, ALWAYS) /* PlayerRespawnUnit, Player_Update */
FIELD(sniper_zoom, DIRECT, 0x3BC, F32, 1, ALWAYS)       /* PlayerSniperControls */
FIELD(sniper_pitch, DIRECT, 0x3C0, F32, 1, EQUAL(0x48, 5)) /* GunEffectsTextShow as the view starts, PlayerSniperControls */
FIELD(sniper_zoom_speed, DIRECT, 0x3C4, F32, 1, EQUAL(0x48, 5)) /* the same two */
FIELD(sniper_pitch_speed, DIRECT, 0x3C8, F32, 1, EQUAL(0x48, 5)) /* the same two */
FIELD(sniper_yaw_speed, DIRECT, 0x3CC, F32, 1, EQUAL(0x48, 5)) /* the same two */
FIELD(sniper_recoil_pitch, DIRECT, 0x3D0, F32, 1, EQUAL(0x48, 5)) /* PlayerSniperControls; nothing sets it as the view starts */
FIELD(sniper_recoil_yaw, DIRECT, 0x3D4, F32, 1, EQUAL(0x48, 5)) /* the same */
FIELD(sniper_recoil_decay, DIRECT, 0x3D8, F32, 1, EQUAL(0x48, 5)) /* the same */
FIELD(jetpack_latch, DIRECT, 0x3DC, U32, 1, ALWAYS)     /* PlayerBattloidControls */
FIELD(flip_latch, DIRECT, 0x3E4, U32, 1, ALWAYS)        /* PlayerFighterControls */
FIELD(lock_on_time, DIRECT, 0x3E8, U32, 1, ALWAYS)      /* PlayerControlsReadSecondTrigger; nothing sets it at first, and it reads it */
FIELD(start_unit, DIRECT, 0x3EC, S32, 1, ALWAYS)        /* Player_Load */
FIELD(start_mode, DIRECT, 0x3F0, S32, 1, ALWAYS)        /* Player_Load */
FIELD(start_speed, DIRECT, 0x3F8, F32, 1, ALWAYS)       /* Player_Load sets it, PlayerGetStartSpeed */
FIELD(bounds_bits, DIRECT, 0x3FC, FLAGS, 1, ALWAYS)     /* PlayerKeepInsideBounds */
FIELD(no_ammo_sound_time, DIRECT, 0x400, U32, 1, ALWAYS) /* Player_Update */
FIELD(cheat_target, DIRECT, 0x404, HANDLE, 1, ALWAYS)   /* Player_Update */
FIELD(cheat_target_time, DIRECT, 0x408, U32, 1, ALWAYS) /* Player_Update */

/* What every entity but the missiles and the flares has: EntityInitialize sets all of them but the ones
   whose note says nothing does, and the function that starts each of the 65 types calls it (looked at one
   by one) */
OBJECTS(Entity, 2, 0x268, 0)
TYPES(0, 64)
FIELD(flags, DIRECT, 0x004, FLAGS, 1, ALWAYS)           /* EntityUpdate: the triggers 4 and 8, the special action 0x20 */
FIELD(position, DIRECT, 0x008, F32, 3, ALWAYS)          /* EntityStart's; GameObjectGetTransform, AIInitialize */
FIELD(velocity, DIRECT, 0x014, F32, 3, ALWAYS)          /* EntityUpdate (launch_speed), MissileLeaveTube */
FIELD(control_forward, DIRECT, 0x020, F32, 1, ALWAYS)   /* EntityControlForce */
FIELD(control_sideways, DIRECT, 0x024, F32, 1, ALWAYS)  /* EntityControlForce */
FIELD(control_jetpack, DIRECT, 0x028, F32, 1, ALWAYS)   /* EntityControlForce */
FIELD(control_boost, DIRECT, 0x02C, F32, 1, ALWAYS)     /* EntityControlForce, EntityRecharge */
FIELD(orientation, DIRECT, 0x030, F32, 9, ALWAYS)       /* MatrixSetEulerAngles' matrix; GameObjectCopyMatrix */
FIELD(pitch_speed, DIRECT, 0x054, F32, 1, ALWAYS)       /* GameObjectUpdateAimTurn */
FIELD(yaw_speed, DIRECT, 0x058, F32, 1, ALWAYS)         /* GameObjectUpdateAimTurn */
FIELD(roll_speed, DIRECT, 0x05C, F32, 1, ALWAYS)        /* GameObjectUpdateRollTurn */
FIELD(turn, DIRECT, 0x060, F32, 1, ALWAYS)              /* GameObjectUpdateAimTurn */
FIELD(control_pitch, DIRECT, 0x064, F32, 1, ALWAYS)     /* GameObjectUpdateAimTurn */
FIELD(control_roll, DIRECT, 0x068, F32, 1, ALWAYS)      /* GameObjectUpdateRollTurn */
FIELD(roll_angle, DIRECT, 0x06C, F32, 1, ALWAYS)        /* GameObjectUpdateRollTurn */
FIELD(roll_target, DIRECT, 0x070, F32, 1, ALWAYS)       /* GameObjectUpdateRollTurn */
FIELD(knock_back_count, DIRECT, 0x074, S32, 1, ALWAYS)  /* EntityUpdate counts it down */
FIELD(knock_back, DIRECT, 0x078, F32, 3, ALWAYS)        /* EntityUpdate halves it */
FIELD(motion_flags, DIRECT, 0x084, FLAGS, 1, ALWAYS)    /* the types' movement; VeritechEnterBattloid */
FIELD(last_motion_flags, DIRECT, 0x088, FLAGS, 1, ALWAYS) /* GameObjectUpdateSceneTransform */
FIELD(move_steering, DIRECT, 0x0A0, HANDLE, 1, ALWAYS)  /* SteeringDestroy */
FIELD(turn_steering, DIRECT, 0x0A4, HANDLE, 1, ALWAYS)  /* SteeringDestroy */
FIELD(gun_ammo, DIRECT, 0x0A8, F32, 1, ALWAYS)          /* EntityRecharge, the weapons' fire through Weapon's ammo */
FIELD(missiles, DIRECT, 0x0B0, F32, 1, ALWAYS)          /* EntityRecharge, VeritechSetPack */
FIELD(hit_points, DIRECT, 0x174, F32, 1, ALWAYS)        /* EntityTakeDamage, EntityRecharge */
FIELD(boost_energy, DIRECT, 0x178, F32, 1, ALWAYS)      /* EntityRecharge */
FIELD(pack_armor, DIRECT, 0x17C, F32, 1, ALWAYS)        /* EntityTakeDamage takes from it first; VeritechSetPack */
FIELD(pack, DIRECT, 0x180, S32, 1, ALWAYS)              /* VeritechSetPack */
FIELD(side, DIRECT, 0x184, S32, 1, ALWAYS)              /* EntityTakeDamage (SidesAreHostile), EntityAIPoolUpdate */
FIELD(sniper_charge, DIRECT, 0x188, F32, 1, ALWAYS)     /* PlayerSniperControls, VeritechSniperFire; nothing sets it at first, and the first reads it */
FIELD(controller, DIRECT, 0x18C, HANDLE, 1, ALWAYS)     /* EntityRecharge and EntityTakeDamage: a Player's for a player's */
FIELD(carried, DIRECT, 0x190, HANDLE, 1, ALWAYS)        /* VeritechGuardianChangeMode, PlayerControlsReadButtons */
FIELD(ai, DIRECT, 0x198, S32, 1, ALWAYS)                /* EntityGetAI: its number in EntityAIs */
FIELD(lock_on, DIRECT, 0x1A0, U32, 1, ALWAYS)           /* EntityLockOnInitialize, ObjectGetTargetHandle */
FIELD(lock_count, DIRECT, 0x1A4, S16, 1, ALWAYS)        /* EntityLockOnInitialize, EntitySetTarget */
FIELD(lock_targets, DIRECT, 0x1A8, HANDLE, 4, WITHIN16(0x1A4)) /* EntitySetTarget, ObjectListContainsHandle */
FIELD(target_handle, DIRECT, 0x1CC, HANDLE, 1, ALWAYS)  /* EntitySetTimedField, ObjectGetTargetHandle */
FIELD(target_hold_end, DIRECT, 0x1D0, U32, 1, ALWAYS)   /* EntitySetTimedField, EntityDelayTimer */
FIELD(retarget_time, DIRECT, 0x1D4, U32, 1, ALWAYS)     /* EntitySetTimedField, EntityDelayTimer; nothing sets it at first, and both read it */
FIELD(targeted_time, DIRECT, 0x1D8, U32, 1, ALWAYS)     /* EntitySetTarget */
FIELD(incoming_missiles, DIRECT, 0x1DC, HANDLE, 4, ALWAYS) /* Missile_DestroySceneObject, EntityAddIncomingMissile */
FIELD(incoming_since, DIRECT, 0x1EC, U32, 4, ALWAYS)    /* the same; GameObjectResolveTarget */
FIELD(launch_speed, DIRECT, 0x260, F32, 1, ALWAYS)      /* EntityUpdate */
FIELD(missile_volley, DIRECT, 0x264, S32, 1, ALWAYS)    /* VeritechInitialize, VeritechSetPack */

/* The 13 veritechs; their mode is the entry's state (0 Battloid, 1 Guardian, 2 Fighter, 3 the sniper's
   view, the others the changes). VeritechInitialize sets them, but for the one whose note says nothing does. */
OBJECTS(Veritech, 2, 0x308, 0)
TYPES(0, 0)
TYPES(26, 29)
TYPES(56, 63)
FIELD(pack_weapon, DIRECT, 0x2A4, HANDLE, 1, ALWAYS)    /* VeritechSetPack, VeritechDestroyChildObjects */
FIELD(decoy_wait, DIRECT, 0x2BC, S32, 1, ALWAYS)        /* VeritechFighterSpecialAction; nothing sets it at first, and it reads it */
FIELD(missile_target, DIRECT, 0x2C0, HANDLE, 1, ALWAYS) /* VeritechTrackMissile */
FIELD(transform_wait, DIRECT, 0x2D0, U32, 1, ALWAYS)
FIELD(reentering, DIRECT, 0x2F8, U32, 1, ALWAYS)        /* VeritechEnterBattloid */
FIELD(fixed_specs, DIRECT, 0x2FC, U32, 1, ALWAYS)       /* VeritechEnterBattloid and the other modes */
FIELD(force_battloid, DIRECT, 0x300, U32, 1, ALWAYS)    /* VeritechResetVelocity */
FIELD(remove_time, DIRECT, 0x304, U32, 1, ALWAYS)

/* FlareInitFromSpawn sets these, and not the rest of its Entity */
OBJECTS(Flare, 2, 0x2A4, 0)
TYPES(69, 69)
FIELD(flags, DIRECT, 0x004, FLAGS, 1, ALWAYS)
FIELD(position, DIRECT, 0x008, F32, 3, ALWAYS)
FIELD(velocity, DIRECT, 0x014, F32, 3, ALWAYS)
FIELD(orientation, DIRECT, 0x030, F32, 9, ALWAYS)
FIELD(hit_points, DIRECT, 0x174, F32, 1, ALWAYS)
FIELD(controller, DIRECT, 0x18C, HANDLE, 1, ALWAYS)     /* the entity that let it go */
FIELD(hits_left, DIRECT, 0x284, S32, 1, ALWAYS)
FIELD(side, DIRECT, 0x288, S32, 1, ALWAYS)              /* MissileComputeSteering compares it */
FIELD(angles, DIRECT, 0x28C, F32, 3, ALWAYS)

/* The missiles: MissileBeginFlight sets these, and not the rest of its Entity. State 0 is the wait in
   the launcher, 1 the drift from the tube, 2 the flight. */
OBJECTS(Missile, 2, 0x3CC, 0)
TYPES(70, 77)
FIELD(flags, DIRECT, 0x004, FLAGS, 1, ALWAYS)
FIELD(move_steering, DIRECT, 0x0A0, HANDLE, 1, ALWAYS)
FIELD(turn_steering, DIRECT, 0x0A4, HANDLE, 1, ALWAYS)
FIELD(hit_points, DIRECT, 0x174, F32, 1, ALWAYS)
FIELD(controller, DIRECT, 0x18C, HANDLE, 1, ALWAYS)     /* the entity that fired it (MissileResolveOwnerOrDestroy) */
FIELD(target, DIRECT, 0x270, HANDLE, 1, ALWAYS)         /* MissileComputeSteering changes it */
FIELD(swing, DIRECT, 0x27C, F32, 4, ALWAYS)             /* four random numbers of its path, from +0x27C */
FIELD(warheads, DIRECT, 0x2A0, S32, 1, ALWAYS)          /* MissileLeaveTube, MissileIgnite */
FIELD(ai_level, DIRECT, 0x2A8, S32, 1, ALWAYS)          /* MissileUpdateWarheads */
FIELD(side, DIRECT, 0x2AC, S32, 1, ALWAYS)              /* MissileComputeSteering */
FIELD(launch_delay, DIRECT, 0x3A4, S32, 1, ALWAYS)      /* Missile_StateMachine: how long state 0 lasts */
FIELD(drift_time, DIRECT, 0x3A8, S32, 1, ALWAYS)        /* MissileLeaveTube: how long state 1 lasts */
FIELD(launcher, DIRECT, 0x3AC, HANDLE, 1, ALWAYS)       /* MissileLaunch's copy, from +0x3AC: MissileLeaveTube */
FIELD(tube, DIRECT, 0x3BC, S32, 1, ALWAYS)              /* MissileLaunch's copy */

/* Once out of the tube: MissileLeaveTube sets these, the warheads' of as many as it has. MissileIntegrateDrift,
   MissileAdvance and MissileUpdateWarheads move them. */
OBJECTS(MissileOut, 2, 0x3CC, 1)
TYPES(70, 77)
FIELD(position, DIRECT, 0x008, F32, 3, ALWAYS)
FIELD(velocity, DIRECT, 0x014, F32, 3, ALWAYS)
FIELD(orientation, DIRECT, 0x030, F32, 9, ALWAYS)
FIELD(step_position, DIRECT, 0x28C, F32, 3, ALWAYS)
FIELD(flying_1, DIRECT, 0x2C0, U32, 1, OVER(0x2A0, 0))  /* 1 while the warhead flies */
FIELD(swing_1, DIRECT, 0x2C8, F32, 4, OVER(0x2A0, 0))   /* start_angle, swing, turn_time, swing_time */
FIELD(place_1, DIRECT, 0x2D8, F32, 3, OVER(0x2A0, 0))
FIELD(flying_2, DIRECT, 0x2FC, U32, 1, OVER(0x2A0, 1))
FIELD(swing_2, DIRECT, 0x304, F32, 4, OVER(0x2A0, 1))
FIELD(place_2, DIRECT, 0x314, F32, 3, OVER(0x2A0, 1))
FIELD(flying_3, DIRECT, 0x338, U32, 1, OVER(0x2A0, 2))
FIELD(swing_3, DIRECT, 0x340, F32, 4, OVER(0x2A0, 2))
FIELD(place_3, DIRECT, 0x350, F32, 3, OVER(0x2A0, 2))
FIELD(flying_4, DIRECT, 0x374, U32, 1, OVER(0x2A0, 3))
FIELD(swing_4, DIRECT, 0x37C, F32, 4, OVER(0x2A0, 3))
FIELD(place_4, DIRECT, 0x38C, F32, 3, OVER(0x2A0, 3))

/* Once lit: MissileIgnite sets these and asks for state 2. Its target's distance (+0x278) is left out: only
   MissileComputeSteering sets it, at its first turn. */
OBJECTS(MissileLit, 2, 0x3CC, 2)
TYPES(70, 77)
FIELD(ignition_time, DIRECT, 0x298, U32, 1, ALWAYS)     /* MissileUpdateWarheads */
FIELD(next_steer_time, DIRECT, 0x29C, U32, 1, ALWAYS)   /* MissileFlightUpdate */

/* What every weapon has (each type's started message, 0xFFF9, sets the owner), but the two packs (12, 13),
   which never fire */
OBJECTS(Weapon, 3, 0x1C, 0)
TYPES(0, 11)
TYPES(14, 45)
FIELD(owner, DIRECT, 0x04, HANDLE, 1, ALWAYS)           /* WeaponFireCheck, GunPodWeaponInit, MissileLauncherInitialize */
FIELD(last_shot, DIRECT, 0x10, U32, 1, ALWAYS)          /* WeaponFireCheck reads it; only Weapon 33 sets it at first */

/* The mission's script: each trigger's answer, and which actions are done */
OBJECTS(Trigger, 8, 0x40, 0)
TYPES(0, 15)
FIELD(flags, DIRECT, 0x20, FLAGS, 1, ALWAYS)            /* TriggerInitialize */
FIELD(state, DIRECT, 0x2C, FLAGS, 1, ALWAYS)            /* TriggerInitialize, TriggerFlagSet and TriggerFlagClear: 2, true now */
OBJECTS(Action, 9, 0x50, 0)
TYPES(0, 36)
FIELD(done, DIRECT, 0x40, U32, 1, ALWAYS)               /* each action's start clears it, its run sets it */

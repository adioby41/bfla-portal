# Graph Report - project  (2026-11-24)

## Corpus Check
- Large corpus: 551 files · ~301,625 words. Semantic extraction will be expensive (many Claude tokens). Consider running on a subfolder.

## Summary
- 4017 nodes · 10912 edges · 213 communities (140 shown, 73 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 1373 edges (avg confidence: 0.94)
- Token cost: 200,768 input · 0 output

## Community Hubs (Navigation)
- HTMX (библиотека)
- Спортсмены: слияние и гости
- Соревнования и программа
- Аналитика: расчёты
- Протоколы: страницы видов
- Скилл arena (служебное)
- Роли, шапка, документы
- Проверка заявок
- Онлайн-табло
- Заявки: модели и админка
- Иностранцы и миграции
- Заявка иностранца
- Загрузка архивных протоколов
- Командный зачёт
- Регионы и документы спортсменов
- Импорт ЛР с WA
- Выход в следующий круг
- Открытый режим: импорт таблиц
- Приём потока Lynx
- Эстафеты
- Стартовые и круги Lynx
- Круги и квалификация
- Бот и life-api
- Миграции athletes/accounts
- Списки спортсменов, пагинация
- Миграции competitions
- Инструменты: разряды, сборная
- Страницы заявок
- Голосование (vote-api)
- Тестовое соревнование ЧРБ
- Тренеры: привязка и слияние
- Старт без заявок
- Основные виды и топ-10
- Табло «сейчас идёт»
- Рекорды РБ
- Разряды
- Аналитика: витрина
- Профиль WA
- Результаты и перепрыжка
- Приём онлайн-результатов
- apps/lynx
- apps/athletes
- apps/athletes
- apps/live
- apps/competitions
- apps/competitions
- config/version.py
- apps/athletes
- apps/protocols
- apps/protocols
- ?
- apps/lynx
- tests/test_e2e_audit.py
- deploy/life-api
- docker-compose.yml
- apps/live
- docs/TZ.md
- apps/entries
- apps/lynx
- tests/test_final_entry.py
- apps/athletes
- apps/athletes
- apps/athletes
- apps/athletes
- apps/accounts
- tests/test_venues.py
- apps/competitions
- apps/competitions
- apps/competitions
- apps/live
- apps/lynx
- apps/lynx
- apps/protocols
- .github/workflows
- tools/parse_chrb_protocols.py
- apps/athletes
- tests/test_documents_submissions.py
- apps/competitions
- apps/lynx
- tests/test_lynx_evt.py
- .github/workflows
- apps/scoring
- tests/test_lynx_ingest.py
- apps/live
- apps/live
- docs/TZ.md
- apps/athletes
- apps/lynx
- apps/protocols
- tests/test_round2.py
- tests/test_public_audit.py
- tests/test_uploads.py
- apps/accounts
- apps/live
- tests/test_lynx_finish.py
- apps/accounts
- docker-compose.prod.yml
- docker-compose.prod.yml
- docs/checklists
- docs/TZ.md
- apps/accounts
- apps/competitions
- docker-compose.prod.yml
- docs/checklists
- docs/checklists
- tests/test_vote_api.py
- static/js
- tests/test_results_entry.py
- apps/athletes
- apps/entries
- docker-compose.prod.yml
- docs/checklists
- docs/research
- docs/guides
- docs/guides
- tests/test_new_athletes.py
- tests/test_open_mode.py
- apps/lynx
- apps/accounts
- apps/accounts
- apps/entries
- apps/protocols
- docker-compose.prod.yml
- docker-compose.prod.yml
- docker-compose.prod.yml
- docs/checklists
- docs/checklists
- docs/checklists
- tests/test_bulk_import.py
- apps/accounts
- .claude/skills
- docs/guides
- apps/entries
- docker-compose.prod.yml
- docker-compose.prod.yml
- docs/guides
- docs/guides
- apps/lynx
- docs/checklists
- static/js
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- docs/guides
- docs/research
- static/js
- apps/competitions
- apps/entries
- docs/guides
- apps/athletes
- apps/athletes
- apps/athletes
- apps/athletes
- apps/athletes
- apps/athletes
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/competitions
- apps/entries
- apps/lynx
- apps/protocols
- apps/protocols
- apps/protocols
- apps/protocols
- apps/protocols
- apps/protocols
- apps/protocols
- deploy/backup.sh
- deploy/update.sh
- docs/guides
- docs/research
- docs/research

## God Nodes (most connected - your core abstractions)
1. `Athlete` - 209 edges
2. `Competition` - 184 edges
3. `HeatEntry` - 180 edges
4. `CompetitionEvent` - 144 edges
5. `Entry` - 129 edges
6. `EntryRow` - 121 edges
7. `Discipline` - 114 edges
8. `Region` - 101 edges
9. `Heat` - 77 edges
10. `Organization` - 62 edges

## Surprising Connections (you probably didn't know these)
- `test_relay_disciplines_exist_and_mixed_flag()` --uses--> `Discipline`  [INFERRED]
  tests/test_relays.py → apps/competitions/models.py
- `test_competition_form_blocks_second_live_in_same_group()` --uses--> `Competition`  [INFERRED]
  tests/test_lynx_ingest.py → apps/competitions/models.py
- `test_calendar_upcoming_and_past_tabs()` --uses--> `Competition`  [INFERRED]
  tests/test_manage_and_changes.py → apps/competitions/models.py
- `test_competition_image_in_calendar_and_header()` --uses--> `Competition`  [INFERRED]
  tests/test_manage_and_changes.py → apps/competitions/models.py
- `test_secretary_cannot_create_or_change_competitions()` --uses--> `Competition`  [INFERRED]
  tests/test_manage_and_changes.py → apps/competitions/models.py

## Import Cycles
- 2-file cycle: `apps/competitions/services/rounds.py -> apps/protocols/services/advance.py -> apps/competitions/services/rounds.py`

## Hyperedges (group relationships)
- **Обмен данными с Lynx (evt → Lynx → lif/lff/табло → мост)** — docs_tz_lynx_evt_format, docs_tz_lif_format, docs_tz_lff_format, docs_tz_scoreboard_output, docs_tz_lynx_bridge, docs_tz_finishlynx_fieldlynx [EXTRACTED 1.00]
- **Чистые сервисные функции apps/*/services** — apps_entries_services_validation, apps_lynx_services_evt, apps_lynx_services_lif, apps_scoring_services_team [INFERRED 0.85]
- **Проверки допуска заявки** — docs_tz_entry_validation, docs_tz_team_limits, docs_tz_age_transfer, docs_tz_deadline_substitutions, docs_tz_federation_license, docs_tz_antidoping_certificate [EXTRACTED 1.00]
- **Полное проведение: заявка → окончательная заявка → старт → результаты → зачёт** — docs_checklists_02_predstavitel_entry_submission, docs_checklists_03_sekretar_polnoe_team_entries_review, docs_checklists_03_sekretar_polnoe_final_entry, docs_checklists_03_sekretar_polnoe_start_lists, docs_checklists_03_sekretar_polnoe_results_entry, docs_checklists_03_sekretar_polnoe_rounds_approval, docs_checklists_03_sekretar_polnoe_protocols_team_scoring [INFERRED 0.85]
- **Без заявок: участники → PIN-операторы → ввод → утверждение → «Из онлайна»** — docs_checklists_04_sekretar_bez_zayavok_participants_import, docs_checklists_04_sekretar_bez_zayavok_operators_pin, docs_checklists_05_operator_pin_login, docs_checklists_05_operator_running_input, docs_checklists_04_sekretar_bez_zayavok_input_control_approval, docs_checklists_06_admin_federacii_from_online [INFERRED 0.85]
- **Правила командного зачёта** — docs_checklists_03_sekretar_polnoe_table1_scoring, docs_checklists_03_sekretar_polnoe_dual_affiliation_scoring, docs_checklists_03_sekretar_polnoe_team_tie_break, docs_checklists_03_sekretar_polnoe_record_bonus, docs_checklists_02_predstavitel_team_limits [INFERRED 0.85]
- **Порядок проведения соревнования через заявки** — docs_guides_02_sekretar_create_competition, docs_guides_02_sekretar_groups_and_program, docs_guides_02_sekretar_publish, docs_guides_02_sekretar_team_entries_review, docs_guides_02_sekretar_final_entry, docs_guides_02_sekretar_start_lists, docs_guides_02_sekretar_lynx_evt_export, docs_guides_02_sekretar_approval, docs_guides_02_sekretar_protocols_and_team_score [EXTRACTED 1.00]
- **Ввод результатов → онлайн «Неофициально» → утверждение** — docs_guides_02_sekretar_result_entry_channels, docs_guides_03_operator_autosave, docs_guides_02_sekretar_lynx_receiver, docs_guides_02_sekretar_live_online, docs_guides_02_sekretar_approval [EXTRACTED 1.00]
- **Источники превышения лимита в RussiaRunning** — docs_research_russiarunning_admin_limit_overflow, docs_research_russiarunning_admin_promo_codes, docs_research_russiarunning_admin_start_list_import, docs_research_russiarunning_admin_corporate_sheet [EXTRACTED 1.00]

## Communities (213 total, 73 thin omitted)

### Community 0 - "HTMX (библиотека)"
Cohesion: 0.08
Nodes (101): A(), ae(), an(), at(), B(), be(), bn(), bt() (+93 more)

### Community 1 - "Спортсмены: слияние и гости"
Cohesion: 0.05
Nodes (52): _federation(), guest_decide(), guests_bulk(), merge_athletes(), merge_coaches(), review_decide(), review_list(), Athlete (+44 more)

### Community 2 - "Соревнования и программа"
Cohesion: 0.04
Nodes (34): AgeGroupInline, CompetitionEventInline, AgeGroupForm, Meta, EventForm, program(), Command, AgeGroup (+26 more)

### Community 3 - "Аналитика: расчёты"
Cohesion: 0.05
Nodes (49): age_pyramid(), _all_bests(), all_time(), all_time_wa(), athlete_profile(), athlete_rank(), Best, _better() (+41 more)

### Community 4 - "Протоколы: страницы видов"
Cohesion: 0.05
Nodes (51): plan(), ProtocolIssue, Kind, Meta, round_name(), event_titles(), lynx_discipline(), protocol_discipline() (+43 more)

### Community 5 - "Скилл arena (служебное)"
Cohesion: 0.07
Nodes (63): advance(), agent_ids(), _agents_arg(), alive_ids(), ArenaError, attack_out(), bracket_sizes(), build_parser() (+55 more)

### Community 6 - "Роли, шапка, документы"
Cohesion: 0.05
Nodes (26): online_now(), roles(), allowed_secretary(), can_manage(), competition_of(), is_federation_admin(), is_organizer(), managed_competitions() (+18 more)

### Community 7 - "Проверка заявок"
Cohesion: 0.10
Nodes (57): rules_for(), age_participations(), _age_participations(), AgeGroupInfo, AthleteInfo, check_documents(), add(), check_relay_squads() (+49 more)

### Community 8 - "Онлайн-табло"
Cohesion: 0.05
Nodes (40): _affiliation(), _attempt_cells(), _bar_now(), _base_row(), _current_round(), event_view(), filter_kind(), _has_input() (+32 more)

### Community 9 - "Заявки: модели и админка"
Cohesion: 0.06
Nodes (42): EntryAdmin, EntryRowInline, Entry, Meta, Status, EntryRow, Meta, Participation (+34 more)

### Community 10 - "Иностранцы и миграции"
Cohesion: 0.05
Nodes (22): Migration, test_returned_entry_can_be_fixed_after_deadline(), _run60(), test_resave_keeps_thousandths(), test_save_touches_only_posted_entries(), test_stale_page_does_not_overwrite_newer_result(), test_entry_in_final_forming_cannot_be_withdrawn(), test_foreign_secretary_cannot_decide_entry() (+14 more)

### Community 11 - "Заявка иностранца"
Cohesion: 0.05
Nodes (30): apply(), _choices_from_post(), _client_ip(), ForeignForm, Meta, organizer_decide(), ForeignApplication, Antidoping (+22 more)

### Community 12 - "Загрузка архивных протоколов"
Cohesion: 0.08
Nodes (36): Command, age_group(), beyond_record(), blank_single_round(), collapse_repeats(), _fill(), _find(), fix_final_copies() (+28 more)

### Community 13 - "Командный зачёт"
Cohesion: 0.09
Nodes (38): CompetitionForm, Meta, collect_results(), _final_items(), _has_result(), points_by_item(), scored_rows(), scoring_for() (+30 more)

### Community 14 - "Регионы и документы спортсменов"
Cohesion: 0.05
Nodes (34): Region, Kind, Meta, AthleteDocument, Kind, Meta, document_valid_on(), expires_soon() (+26 more)

### Community 15 - "Импорт ЛР с WA"
Cohesion: 0.07
Nodes (27): Command, BestResult, Meta, PersonalBest, Meta, SeasonBest, Meta, SportsRank (+19 more)

### Community 16 - "Выход в следующий круг"
Cohesion: 0.06
Nodes (30): CompetitionEvent, Meta, advance_lines(), after_confirm(), build_from_rules(), build_next_round(), default_advance(), drop_last_round() (+22 more)

### Community 17 - "Открытый режим: импорт таблиц"
Cohesion: 0.13
Nodes (45): import_rows(), read_table(), fingerprint(), ev(), _login(), _operator(), _relay(), test_athlete_card_hides_unpublished_competitions() (+37 more)

### Community 18 - "Приём потока Lynx"
Cohesion: 0.07
Nodes (28): Command, log(), main(), on_data(), decode(), local_now(), log_files(), looks_utf16() (+20 more)

### Community 19 - "Эстафеты"
Cohesion: 0.08
Nodes (31): _can_compose(), competition_relays(), _event_for(), _guard(), relay_clear(), relay_confirm(), relay_save(), relays() (+23 more)

### Community 20 - "Стартовые и круги Lynx"
Cohesion: 0.06
Nodes (29): default_round(), lynx_field_round(), Heat, Meta, Round, assign_bibs(), BibPerson, blocked_events() (+21 more)

### Community 21 - "Круги и квалификация"
Cohesion: 0.06
Nodes (32): qualifiers(), HeatEntry, Meta, Status, pick_final_tech(), recompute_event(), _result_widths(), _entries() (+24 more)

### Community 22 - "Бот и life-api"
Cohesion: 0.09
Nodes (33): until(), AIError, _post(), provider(), review(), summary(), _week(), add_days() (+25 more)

### Community 23 - "Миграции athletes/accounts"
Cohesion: 0.04
Nodes (25): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+17 more)

### Community 24 - "Списки спортсменов, пагинация"
Cohesion: 0.06
Nodes (27): paginate(), int_param(), year_param(), medals(), mark_records(), _norm(), top_results(), _analytics() (+19 more)

### Community 25 - "Миграции competitions"
Cohesion: 0.04
Nodes (24): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+16 more)

### Community 26 - "Инструменты: разряды, сборная"
Cohesion: 0.09
Nodes (22): test_record_in_protocols_and_public_page(), main(), merge_draft(), merge_kms(), norm_event(), norm_rank(), read_block(), to_number() (+14 more)

### Community 27 - "Страницы заявок"
Cohesion: 0.12
Nodes (34): organization_athletes(), athlete_label(), entry_rows_xlsx(), add_row(), _after_deadline(), athlete_list(), _athletes_context(), builder() (+26 more)

### Community 28 - "Голосование (vote-api)"
Cohesion: 0.09
Nodes (23): admin_login_html(), ballots(), ballots_csv(), ballots_html(), cast_vote(), check_telegram(), db(), Handler (+15 more)

### Community 29 - "Тестовое соревнование ЧРБ"
Cohesion: 0.08
Nodes (24): repair_entries(), _split_name(), _stand_in_seed(), format_result(), format_time(), result_spec(), ResultSpec, _time_example() (+16 more)

### Community 30 - "Тренеры: привязка и слияние"
Cohesion: 0.08
Nodes (23): Command, Coach, Meta, link_coaches(), duplicate_groups(), find_matching(), merge_coaches(), upgrade_names() (+15 more)

### Community 31 - "Старт без заявок"
Cohesion: 0.09
Nodes (29): add_participant(), athlete_by_bib(), _column(), event_lookup(), EvtReport, find_athlete(), find_event(), get_athlete() (+21 more)

### Community 32 - "Основные виды и топ-10"
Cohesion: 0.09
Nodes (17): Command, best_points(), main_disciplines(), _manual(), update_main_disciplines(), Discipline, Group, Meta (+9 more)

### Community 33 - "Табло «сейчас идёт»"
Cohesion: 0.08
Nodes (24): field_complete(), now_running(), pick_day(), LiveAttemptAdmin, LiveStateAdmin, LiveAttempt, Meta, LiveRun (+16 more)

### Community 34 - "Рекорды РБ"
Cohesion: 0.08
Nodes (17): Command, NationalRecord, Category, Meta, import_records(), oldest_birth_year(), parse_date(), parse_discipline() (+9 more)

### Community 35 - "Разряды"
Cohesion: 0.07
Nodes (24): event_key(), rank_for(), _table(), thresholds(), has_table(), Performance, points(), top() (+16 more)

### Community 36 - "Аналитика: витрина"
Cohesion: 0.08
Nodes (17): QualifyingStandardAdmin, Command, build(), _mean(), AthleteSeason, Meta, DisciplineSeason, Meta (+9 more)

### Community 37 - "Профиль WA"
Cohesion: 0.08
Nodes (18): Command, Command, Achievement, Meta, category(), rebuild_national_titles(), discipline_code(), _discipline_map() (+10 more)

### Community 38 - "Результаты и перепрыжка"
Cohesion: 0.09
Nodes (22): next_jump_off(), display_result(), final_eight(), format_jump_off(), format_time(), is_false_start(), is_road(), parse_jump_off() (+14 more)

### Community 39 - "Приём онлайн-результатов"
Cohesion: 0.09
Nodes (15): approve_event(), _live_filter(), approve(), approve_run(), _attempt_text(), _event_blocks(), _lynx_numbers(), monitor() (+7 more)

### Community 40 - "apps/lynx"
Cohesion: 0.09
Nodes (13): TimerRow, apply_timer(), handle_frame(), _last_round(), live_competition(), live_round(), Router, start_order() (+5 more)

### Community 41 - "apps/athletes"
Cohesion: 0.10
Nodes (14): AthleteImport, CoachImport, ExcelImportMixin, _norm(), _region_names(), regions(), _school_names(), SchoolImport (+6 more)

### Community 42 - "apps/athletes"
Cohesion: 0.11
Nodes (16): NewAthleteRequest, Meta, Status, Sex, add(), decide(), NewAthleteForm, _organization() (+8 more)

### Community 43 - "apps/live"
Cohesion: 0.10
Nodes (17): allowed_statuses(), _apply(), attempt_done(), _base(), _check_status(), current_attempt(), _entered(), _has_mark() (+9 more)

### Community 44 - "apps/competitions"
Cohesion: 0.09
Nodes (15): auto_minutes(), Bar, _bars(), build(), clean_minutes(), duration(), Lane, lane_name() (+7 more)

### Community 45 - "apps/competitions"
Cohesion: 0.13
Nodes (17): callroom_edit(), competitions_template(), delete(), delete_event(), delete_group(), delete_round(), edit(), _federation() (+9 more)

### Community 46 - "config/version.py"
Cohesion: 0.10
Nodes (11): parse_version(), read_version(), test_footer_shows_version_only_to_admin(), test_parse_version(), test_read_version_without_file(), main(), parse(), render() (+3 more)

### Community 47 - "apps/athletes"
Cohesion: 0.14
Nodes (16): _clean(), _discipline_key(), map_header(), parse_entry_rows(), ParsedAthlete, ParseResult, read_entries_sheet(), split_latin_name() (+8 more)

### Community 48 - "apps/protocols"
Cohesion: 0.12
Nodes (17): fill_entry(), _filled(), format_mark(), mark_absent(), no_mark(), normalize_cell(), normalize_time_text(), parse_mark() (+9 more)

### Community 49 - "apps/protocols"
Cohesion: 0.18
Nodes (17): draw_lanes(), draw_order(), heat_count(), HeatPlan, plan_event(), rank_by_seed(), split_into_heats(), Starter (+9 more)

### Community 50 - "?"
Cohesion: 0.07
Nodes (9): AccountsConfig, AnalyticsConfig, AthletesConfig, CompetitionsConfig, EntriesConfig, LiveConfig, LynxConfig, ProtocolsConfig (+1 more)

### Community 51 - "apps/lynx"
Cohesion: 0.12
Nodes (14): horizontal_mark(), _int(), parse_frame(), parse_wind(), split_height(), StreamDecoder, _frames(), _rows() (+6 more)

### Community 52 - "tests/test_e2e_audit.py"
Cohesion: 0.13
Nodes (15): apply_lif(), LifReport, _heat_items(), _post_results(), _setup(), test_full_flow_team_standings_and_ranks(), test_high_jump_results_pdf_height_grid(), test_lif_nh_is_not_disqualification() (+7 more)

### Community 53 - "deploy/life-api"
Cohesion: 0.13
Nodes (10): events(), fetch(), get_url(), _occurrences(), parse(), _parse_dt(), set_url(), _unfold() (+2 more)

### Community 54 - "docker-compose.yml"
Cohesion: 0.07
Nodes (27): condition, env_file, healthcheck, image, volumes, db, redis, DJANGO_ALLOWED_HOSTS (+19 more)

### Community 55 - "apps/live"
Cohesion: 0.14
Nodes (17): _card(), _client_ip(), _context(), _event_for(), event_page(), _events(), heights(), home() (+9 more)

### Community 56 - "docs/TZ.md"
Cohesion: 0.11
Nodes (22): document_valid_on(date), Этап 1. Справочники и база спортсменов, Этап 2. Соревнования и заявки, Допуск и состав по положению, Возрастные группы по годам рождения, Антидопинговый сертификат NADA / ADeL / I Run Clean / RUSADA, База спортсменов, Реестр спортсменов (публичный) (+14 more)

### Community 57 - "apps/entries"
Cohesion: 0.13
Nodes (12): open_workbook(), build_template(), read_upload(), TemplateRow, _text(), UploadRow, _row(), test_add_row_under_lock_and_replacement_takes_sb() (+4 more)

### Community 58 - "apps/lynx"
Cohesion: 0.13
Nodes (11): FieldRow, FinishRow, FinishRun, parse_run(), apply_row(), apply_run(), _sync_participants(), notify() (+3 more)

### Community 59 - "tests/test_final_entry.py"
Cohesion: 0.15
Nodes (19): _entry(), _save(), test_add_pool_athlete_to_extra_event(), test_admin_changes_after_final_opened_appear_in_final(), test_admin_rolls_entry_back_step_by_step(), test_athlete_of_another_team_is_not_in_final_pool(), test_bibs_are_given_in_order_from_competition_range_on_finalize(), test_decline_and_finalize_and_lock() (+11 more)

### Community 60 - "apps/athletes"
Cohesion: 0.16
Nodes (10): Command, ArchiveCompetition, Level, Meta, build(), _groups(), level_of(), test_build_groups_pdf_and_excel() (+2 more)

### Community 62 - "apps/athletes"
Cohesion: 0.14
Nodes (12): AntidopingFilter, ArchiveCompetitionAdmin, AthleteChangeRequestAdmin, AthleteDocumentAdmin, AthleteDocumentInline, CoachAdmin, _DocumentFilter, DocumentSubmissionAdmin (+4 more)

### Community 63 - "apps/athletes"
Cohesion: 0.15
Nodes (12): propose(), ProposeForm, Meta, AthleteChangeRequest, Meta, Status, accept(), _close() (+4 more)

### Community 64 - "apps/accounts"
Cohesion: 0.14
Nodes (8): guide(), guide_docx(), docx_path(), inline(), load(), render(), _table(), test_markdown_render_basics()

### Community 65 - "tests/test_venues.py"
Cohesion: 0.16
Nodes (11): Venue, Kind, Meta, _event(), test_competition_form_creates_new_venue_inline(), test_default_lanes_without_venue_unchanged(), test_indoor_venue_straight_and_oval_lanes(), test_seeded_test_competitions_use_olimpiec_with_four_lane_oval() (+3 more)

### Community 66 - "apps/competitions"
Cohesion: 0.17
Nodes (13): Migration, seed(), forwards(), Migration, short_track_code_base(), Migration, seed_relays(), initial_disciplines() (+5 more)

### Community 67 - "apps/competitions"
Cohesion: 0.15
Nodes (10): default_open(), open_minutes(), rows(), parse_start(), rows(), test_secretary_edits_publishes_and_public_tile_appears(), test_times_follow_sample_pattern(), _timed() (+2 more)

### Community 68 - "apps/competitions"
Cohesion: 0.14
Nodes (7): by_day(), callroom_pdf(), timetable(), PdfUnavailable, render_pdf(), html_protocols(), no_pdf()

### Community 70 - "apps/lynx"
Cohesion: 0.20
Nodes (10): _int(), LifFile, LifRow, _num(), parse_lif(), parse_time(), test_lif_10000m_men(), test_lif_statuses() (+2 more)

### Community 71 - "apps/lynx"
Cohesion: 0.18
Nodes (12): apply_rif(), decode(), _int(), is_false_start(), parse_rif(), RifHeat, RifReport, RifRow (+4 more)

### Community 72 - "apps/protocols"
Cohesion: 0.18
Nodes (10): content_key(), discipline_code(), document_name(), _hash(), issue(), layout_key(), _page(), test_document_names() (+2 more)

### Community 73 - ".github/workflows"
Cohesion: 0.11
Nodes (17): jobs, pytest, name, on, pull_request, push, permissions, contents (+9 more)

### Community 74 - "tools/parse_chrb_protocols.py"
Cohesion: 0.18
Nodes (10): clean_mark(), page_event(), parse(), person(), parse_relay(), pdf_pages(), item_key(), main() (+2 more)

### Community 75 - "apps/athletes"
Cohesion: 0.15
Nodes (7): AthleteForm, Meta, Command, find_duplicate(), import_athletes(), ImportStats, _region()

### Community 76 - "tests/test_documents_submissions.py"
Cohesion: 0.21
Nodes (12): DocumentSubmission, Kind, Meta, Status, _pdf(), test_accept_requires_future_date(), test_all_three_documents_at_once_and_contract_fields_hidden_until_file(), test_contract_enables_second_region_until_expiry() (+4 more)

### Community 77 - "apps/competitions"
Cohesion: 0.27
Nodes (14): program_template(), competitions_template(), _date(), _datetime(), _int(), _list(), parse_competitions(), parse_program() (+6 more)

### Community 78 - "apps/lynx"
Cohesion: 0.13
Nodes (12): _live_field_rows(), absent_bibs(), event_live_rows(), missing_attempts(), next_bib(), test_absent_athletes_are_skipped_for_next(), test_live_high_jump_places_by_failures(), cell() (+4 more)

### Community 79 - "tests/test_lynx_evt.py"
Cohesion: 0.27
Nodes (13): athlete_line(), _clean(), EvtAthlete, EvtHeat, EvtRelayTeam, heat_line(), render_evt(), _parse_reference() (+5 more)

### Community 80 - ".github/workflows"
Cohesion: 0.12
Nodes (16): jobs, security, name, on, pull_request, permissions, contents, pull-requests (+8 more)

### Community 81 - "apps/scoring"
Cohesion: 0.20
Nodes (9): kind(), PartScore, points(), running_totals(), _seconds(), test_edmonton_2001_decathlon_dvorak(), test_edmonton_2001_heptathlon_prokhorova(), test_missing_and_bad_marks_give_zero() (+1 more)

### Community 82 - "tests/test_lynx_ingest.py"
Cohesion: 0.21
Nodes (10): _feed(), _setup(), test_competition_form_blocks_second_live_in_same_group(), test_high_jump_cells_per_height(), test_long_jump_attempts_wind_and_current_athlete(), test_online_page_is_public_and_shows_missing(), test_secretary_approves_event_into_protocol(), test_timer_from_board_port_sets_seconds() (+2 more)

### Community 83 - "apps/live"
Cohesion: 0.26
Nodes (9): _competition(), _import_evt(), _int(), _lynx_numbers(), operator_action(), operators(), participants(), remove_row() (+1 more)

### Community 84 - "apps/live"
Cohesion: 0.17
Nodes (8): add_height(), event_heights(), InputError, next_cell(), parse_height(), remove_height(), start_height_cells(), clean_heights()

### Community 85 - "docs/TZ.md"
Cohesion: 0.18
Nodes (13): Эталонные фикстуры expected_*.json, План разработки, Этап 0. Каркас, Этап 3. Стартовые протоколы и выгрузка в Lynx, Этап 4. Результаты, разряды, итоговый протокол, Этап 5. Командный зачёт, Этап 6. Пилот на данных Чемпионата РБ 2026, Принадлежность (двойная через дефис) (+5 more)

### Community 86 - "apps/athletes"
Cohesion: 0.36
Nodes (9): _date(), _norm(), parse_athletes(), parse_coaches(), parse_schools(), Parsed, _rows(), _text() (+1 more)

### Community 87 - "apps/lynx"
Cohesion: 0.21
Nodes (8): _bib(), decode(), _dt(), _int(), _parse_date(), _parse_dt(), parse_evt(), ParsedHeat

### Community 88 - "apps/protocols"
Cohesion: 0.25
Nodes (9): HeightRecord, rank_vertical(), full_key(), off_key(), sort_key(), test_jump_off_ranking(), test_vertical_full_tie(), test_vertical_places() (+1 more)

### Community 89 - "tests/test_round2.py"
Cohesion: 0.22
Nodes (10): test_organizer_sees_entries_and_exports_excel(), test_admin_two_stage_import(), test_drafts_hidden_from_organizer_and_team_excel(), test_entry_excel_template_roundtrip(), test_parse_competitions_file(), test_season_from_date_and_previous_season_fallback(), test_seed_from_season_best_and_not_better_than_pb(), test_withdrawn_entry_can_be_edited_and_resubmitted() (+2 more)

### Community 90 - "tests/test_public_audit.py"
Cohesion: 0.18
Nodes (6): _named_finals(), test_final_a_and_b_are_not_merged_by_time(), test_null_byte_is_bad_request(), test_odd_filters_do_not_break_pages(), test_plain_heats_keep_summary_by_time(), test_split_coaches_names_without_patronymic()

### Community 91 - "tests/test_uploads.py"
Cohesion: 0.22
Nodes (6): _plain_static_storage(), _temporary_media(), _png(), test_document_fields_reject_html_and_svg(), test_photo_must_be_real_image(), test_public_media_served_with_safe_headers()

### Community 92 - "apps/accounts"
Cohesion: 0.15
Nodes (8): Organization, Kind, Meta, test_replacement_after_finalize_gets_bib_or_blocked(), test_withdrawn_entry_cannot_be_finalized_back(), users(), test_new_documents_closed_for_representative(), test_secretary_pages_closed_for_representative()

### Community 93 - "apps/live"
Cohesion: 0.17
Nodes (4): Operator, Meta, test_operator_pin_login_and_limits(), test_secretary_pages()

### Community 94 - "tests/test_lynx_finish.py"
Cohesion: 0.19
Nodes (8): _png(), _runs(), test_foul_photo_is_attached_to_attempt(), test_online_page_shows_run_as_unofficial_and_secretary_approves(), test_parse_real_stream_start_list_and_results(), test_russian_finishlynx_statuses(), test_russian_status_codes_from_lynx(), test_secretary_uploads_photofinish_by_file_name()

### Community 95 - "apps/accounts"
Cohesion: 0.23
Nodes (5): Migration, normalize_region_name(), split_affiliation(), test_split_affiliation(), test_split_affiliation_rejects_three_regions()

### Community 96 - "docker-compose.prod.yml"
Cohesion: 0.17
Nodes (12): LIFE_AI_MODEL, LIFE_ANTHROPIC_KEY, LIFE_GEMINI_KEY, LIFE_PASSWORD, LIFE_TG_TIME, LIFE_TG_TOKEN, command, environment (+4 more)

### Community 97 - "docker-compose.prod.yml"
Cohesion: 0.17
Nodes (12): VOTE_ADMIN_PASSWORD, VOTE_BOT_NAME, VOTE_BOT_TOKEN, VOTE_END, VOTE_SECRET, VOTE_START, vote-api, command (+4 more)

### Community 98 - "docs/checklists"
Cohesion: 0.18
Nodes (12): Рекорд РБ +12 очков, Ввод результатов (бег, длина, высота, перепрыжка), Круги и утверждение видов, Дорожки финала по TR 20 жребием, Ветер > +2,0 — «*», не в рекорды и разряды, Контроль ввода и утверждение, Чек-лист 05. Оператор ввода результатов, Длина, тройной, метания: очередь, попытки, финал 8→1 (+4 more)

### Community 99 - "docs/TZ.md"
Cohesion: 0.32
Nodes (11): Вторая версия (после января), Карточка спортсмена (по образцу European Athletics), eTiming (etiming.ru), FinishLynx / FieldLynx, Файлы .lff FieldLynx, Формат результатов .lif, Мост Lynx, Формат lynx.evt (+3 more)

### Community 100 - "apps/accounts"
Cohesion: 0.18
Nodes (7): Profile, Meta, Role, secretaries(), test_manage_list_shows_requests_button_then_start(), test_secretary_can_edit_regulation_settings(), test_representative_cannot_touch_foreign_protocols()

### Community 102 - "apps/competitions"
Cohesion: 0.22
Nodes (3): CompetitionAdmin, DisciplineAdmin, VenueAdmin

### Community 103 - "docker-compose.prod.yml"
Cohesion: 0.20
Nodes (11): LYNX_LOG_DIR, REDIS_URL, build, command, env_file, environment, ports, restart (+3 more)

### Community 104 - "docs/checklists"
Cohesion: 0.20
Nodes (11): Закрытые разделы без входа, Онлайн и Lynx у секретаря (фотофиниш, заступы, lynx.evt), Права доступа по ролям, Чек-лист 07. Lynx, безопасность и сервер, FieldLynx (техника): попытки и приём в протокол, FinishLynx (бег): lynx.evt, табло-выход, приёмник, HTTPS, HSTS, Secure/HttpOnly cookie, ответ 400 вместо 500, «Приёмник Lynx»: порты и последний пакет (+3 more)

### Community 105 - "docs/checklists"
Cohesion: 0.18
Nodes (11): Страница соревнования (Программа, Стартовые, Результаты, Командный зачёт, Call room), Создание и настройки соревнования, Чек-лист 03. Секретарь: полное проведение, Двойная принадлежность: ×1 и ×0,5, Окончательная заявка и нагрудные номера, Группы и программа (виды, круги, Excel), Протоколы PDF и командный зачёт, Стартовые протоколы (жеребьёвка, подъём высот, правила выхода, call room) (+3 more)

### Community 106 - "tests/test_vote_api.py"
Cohesion: 0.20
Nodes (3): signed(), test_telegram_signature(), vote()

### Community 107 - "static/js"
Cohesion: 0.29
Nodes (8): applyFilters(), connect(), favs(), paintFavs(), refresh(), refreshAll(), showTimer(), watchHold()

### Community 108 - "tests/test_results_entry.py"
Cohesion: 0.27
Nodes (8): _entries(), test_high_jump_entry(), test_indoor_has_no_wind_anywhere(), test_long_jump_best_attempt_and_tie(), test_manual_timing_rounds_to_tenth_and_wind_up(), test_results_closed_for_representative(), test_results_pdf_shows_places(), test_track_entry_places_wind_and_statuses()

### Community 109 - "apps/athletes"
Cohesion: 0.27
Nodes (4): accept(), _close(), default_valid_until(), reject()

### Community 110 - "apps/entries"
Cohesion: 0.24
Nodes (4): recipients(), send_status(), status_message(), test_status_message_texts()

### Community 111 - "docker-compose.prod.yml"
Cohesion: 0.20
Nodes (10): env_file, healthcheck, image, restart, volumes, interval, retries, test (+2 more)

### Community 112 - "docs/checklists"
Cohesion: 0.29
Nodes (10): Сквозной сценарий «Тест 2. Чемпионат» (полное проведение), После отправки: отзыв, возврат, закрытие приёма, Чек-лист 02. Представитель команды, Конструктор заявки, Проверка заявочного результата (формат, PB, разумные пределы), Отправка заявки с подтверждением «Данные проверены», Эстафеты: составы и подтверждение, Лимиты «к»: не больше 3 в виде, 2 вида + эстафета (+2 more)

### Community 113 - "docs/research"
Cohesion: 0.24
Nodes (7): Инструкция для представителя команды, Представитель команды, Корпоративный кабинет (квота слотов, представитель организации), Корпоративное участие в Google-таблице, Правила цены (по датам, количеству, категориям), Промокоды RR, Оценки после старта (8 вопросов)

### Community 114 - "docs/guides"
Cohesion: 0.22
Nodes (9): Добавление спортсмена с проверкой федерацией (форма или Excel), Отправка документа в федерацию (взнос, НАДА, договор), Договор о двойной принадлежности, Конструктор заявки, Заявка из Excel, Заявочный результат (из SB), Мои спортсмены (лицензия, НАДА), Участие к / л / в/к (+1 more)

### Community 115 - "docs/guides"
Cohesion: 0.20
Nodes (10): Окончательная заявка (нагрудные номера, PDF/Excel), Подъём высот, Экспорт lynx.evt (FinishLynx / FieldLynx), Участники без заявок (Excel, вставка, по одному, lynx.evt), Стартовые протоколы (Сформировать старт, жеребьёвка), Участники без карточки из базы (перенос через Правки → Из онлайна), Перепрыжка за 1 место, Ввод высоты и шеста (сетка O/X/–/r) (+2 more)

### Community 116 - "tests/test_new_athletes.py"
Cohesion: 0.29
Nodes (7): _form(), test_admin_decides_create_existing_reject_and_permissions(), test_admin_nav_highlights_review_tab_when_there_are_pending_items(), test_file_upload_validates_rows_and_checks_database(), test_my_athletes_tab_counts_only_unanswered(), test_my_entries_moves_past_competitions_to_archive(), test_representative_adds_via_site_exact_duplicate_blocked_new_goes_to_admin()

### Community 117 - "tests/test_open_mode.py"
Cohesion: 0.22
Nodes (7): queue(), _clear_cache(), _guest(), test_guest_link_to_database_athlete(), test_guest_promotion_needs_checks(), test_guest_skip_leaves_queue(), test_guests_bulk_link_exact_and_skip_all_by_competition()

### Community 118 - "apps/lynx"
Cohesion: 0.25
Nodes (5): approve_run(), run_display(), bib_athletes(), _decimal(), round_time_up()

### Community 119 - "apps/accounts"
Cohesion: 0.32
Nodes (4): OrganizationAdmin, ProfileInline, RegionAdmin, UserWithProfileAdmin

### Community 120 - "apps/accounts"
Cohesion: 0.43
Nodes (4): check_image(), check_size(), UploadError, _check_file()

### Community 121 - "apps/entries"
Cohesion: 0.25
Nodes (4): ParticipantError, remove_participant(), _import(), test_participant_with_result_cannot_be_removed()

### Community 122 - "apps/protocols"
Cohesion: 0.29
Nodes (5): wind_needed(), _assign_ranks(), _beats_record(), is_belarusian(), wind_affects()

### Community 123 - "docker-compose.prod.yml"
Cohesion: 0.25
Nodes (7): external, networks, edge, image, restart, services, redis

### Community 124 - "docker-compose.prod.yml"
Cohesion: 0.25
Nodes (8): depends_on, env_file, image, networks, ports, restart, volumes, caddy

### Community 125 - "docker-compose.prod.yml"
Cohesion: 0.25
Nodes (8): volumes, caddy_config, caddy_data, life_data, lynx_logs, media, pgdata, vote_data

### Community 126 - "docs/checklists"
Cohesion: 0.32
Nodes (8): Сквозной сценарий «Тест 1. ДИНАМО» (без заявок), Чек-лист 04. Секретарь: без заявок (онлайн-результаты), Формат «Без заявок» / «Онлайн-результаты», Операторы ввода и PIN (6 цифр), Участник «без карточки из базы», Участники: Excel, вставка, вручную, lynx.evt, PIN не действует через сутки после окончания, «Из онлайна»: перенос участников без карточки в базу

### Community 127 - "docs/checklists"
Cohesion: 0.29
Nodes (7): Спортсмены, тренеры, рекорды (публичные страницы), Главная и календарь соревнований, Чек-лист 01. Публичная часть сайта, Онлайн-результаты: список видов со статусами, Онлайн: страница вида (рекорды, Q/q, PB/SB, реакция, попытки), Реакция < 0,100 — фальстарт, Два устройства и связь: синхронизация без перезагрузки, офлайн

### Community 128 - "docs/checklists"
Cohesion: 0.43
Nodes (8): Мои спортсмены: документы, правки, новые спортсмены, Справочники и админка (импорт, рекорды, пользователи), Правки карточек спортсменов (Было/Станет), Раздел «Правки» со счётчиком ожидающих, Объединение дублей тренеров, Чек-лист 06. Администратор федерации, Документы: взнос (лицензия), НАДА, договор о второй области, Новые спортсмены: поиск похожих и связывание

### Community 129 - "tests/test_bulk_import.py"
Cohesion: 0.43
Nodes (4): _file(), test_bulk_import_errors_load_nothing(), test_bulk_import_schools_coaches_athletes(), test_coach_import_optional_birth_date_column()

### Community 131 - ".claude/skills"
Cohesion: 0.52
Nodes (6): _edge_colour(), put(), slot(), swap(), take(), walk()

### Community 132 - "docs/guides"
Cohesion: 0.29
Nodes (7): В эфире: приём результатов из Lynx, группы портов, Приёмник Lynx, Операторы ввода (PIN), Каналы ввода результатов (Lynx, операторы, секретарь), Инструкция для оператора ввода результатов, Вход оператора по ссылке и PIN, Экспо (волонтёр, оператор, ручная регистрация)

### Community 135 - "docker-compose.prod.yml"
Cohesion: 0.40
Nodes (6): condition, db, redis, depends_on, condition, depends_on

### Community 136 - "docker-compose.prod.yml"
Cohesion: 0.33
Nodes (6): web, build, command, env_file, restart, volumes

### Community 137 - "docs/guides"
Cohesion: 0.40
Nodes (5): Статус заявки (Принята / Возвращена / Отклонена), Отправка заявки с подтверждением, Отозвать, чтобы изменить, Составы эстафет (подтверждение за час до старта), Приём заявок команд (Принять / Отклонить / Вернуть / Править)

### Community 138 - "docs/guides"
Cohesion: 0.40
Nodes (5): Утверждение результатов (Неофициально → Официально), Онлайн (статусы вида, фотофиниш, фото заступов), Итоговые протоколы PDF и командный зачёт, Экран ввода результатов секретаря, Ввод бега (формат времени, ветер, DNS/DNF/DQ)

### Community 140 - "docs/checklists"
Cohesion: 0.40
Nodes (4): Проверка портала БФЛА: порядок и сквозной сценарий, Итог проверки: список ошибок и перепроверка, Подготовка к проверке (смена паролей, устройства, копия базы), Сервер и копии (docker compose, бэкап, update.sh, Caddy)

### Community 141 - "static/js"
Cohesion: 0.70
Nodes (4): busy(), connect(), later(), refresh()

### Community 145 - "apps/competitions"
Cohesion: 0.67
Nodes (3): Migration, seed(), extra_disciplines()

### Community 146 - "docs/guides"
Cohesion: 0.50
Nodes (3): Создание соревнования (настройки по положению, номера, блокировки), Группы и программа (виды в несколько кругов), Формирование следующего круга (дорожки по TR 20)

### Community 147 - "docs/research"
Cohesion: 0.50
Nodes (3): Админка RussiaRunning: как устроена регистрация, Минский полумарафон 2026, RussiaRunning

### Community 148 - "static/js"
Cohesion: 0.67
Nodes (3): init(), apply(), visible()

### Community 151 - "docs/guides"
Cohesion: 0.67
Nodes (3): Инструкция для секретаря соревнований, Формат соревнования: через заявки / без заявок, Секретарь (организатор)

## Knowledge Gaps
- **51 isolated node(s):** `Роли системы (гость, представитель, тренер, организатор, администратор)`, `ЕИС ВФЛА (vfla.lsport.net)`, `Карта страниц (3 зоны)`, `Реестр спортсменов (публичный)`, `Конструктор заявки` (+46 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1374 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **73 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Athlete` connect `Спортсмены: слияние и гости` to `tests/test_bulk_import.py`, `Соревнования и программа`, `Аналитика: расчёты`, `Роли, шапка, документы`, `Заявки: модели и админка`, `Иностранцы и миграции`, `Заявка иностранца`, `Загрузка архивных протоколов`, `Регионы и документы спортсменов`, `Импорт ЛР с WA`, `Выход в следующий круг`, `Открытый режим: импорт таблиц`, `Эстафеты`, `Стартовые и круги Lynx`, `Круги и квалификация`, `Списки спортсменов, пагинация`, `Страницы заявок`, `Тестовое соревнование ЧРБ`, `Тренеры: привязка и слияние`, `Старт без заявок`, `Основные виды и топ-10`, `Рекорды РБ`, `Аналитика: витрина`, `Профиль WA`, `apps/athletes`, `apps/athletes`, `apps/athletes`, `tests/test_e2e_audit.py`, `tests/test_final_entry.py`, `apps/athletes`, `apps/athletes`, `apps/athletes`, `apps/athletes`, `tests/test_documents_submissions.py`, `tests/test_round2.py`, `apps/accounts`, `apps/athletes`, `tests/test_new_athletes.py`, `tests/test_open_mode.py`?**
  _High betweenness centrality (0.078) - this node is a cross-community bridge._
- **Are the 143 inferred relationships involving `Athlete` (e.g. with `build()` and `athlete_profile()`) actually correct?**
  _`Athlete` has 143 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Роли системы (гость, представитель, тренер, организатор, администратор)`, `ЕИС ВФЛА (vfla.lsport.net)`, `Карта страниц (3 зоны)` to the rest of the system?**
  _51 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `HTMX (библиотека)` be split into smaller, more focused modules?**
  _Cohesion score 0.07655677655677656 - nodes in this community are weakly interconnected._
- **Why does `Competition` connect `Соревнования и программа` to `Спортсмены: слияние и гости`, `Протоколы: страницы видов`, `Роли, шапка, документы`, `Проверка заявок`, `Заявки: модели и админка`, `Иностранцы и миграции`, `Заявка иностранца`, `Командный зачёт`, `Регионы и документы спортсменов`, `Выход в следующий круг`, `Открытый режим: импорт таблиц`, `Эстафеты`, `Стартовые и круги Lynx`, `Круги и квалификация`, `Страницы заявок`, `Тестовое соревнование ЧРБ`, `Старт без заявок`, `Табло «сейчас идёт»`, `Рекорды РБ`, `Приём онлайн-результатов`, `apps/lynx`, `apps/competitions`, `tests/test_e2e_audit.py`, `apps/live`, `apps/lynx`, `tests/test_venues.py`, `apps/competitions`, `apps/lynx`, `apps/lynx`, `tests/test_lynx_ingest.py`, `apps/live`, `tests/test_round2.py`, `tests/test_uploads.py`, `apps/competitions`, `tests/test_new_athletes.py`?**
  _High betweenness centrality (0.072) - this node is a cross-community bridge._
- **Are the 122 inferred relationships involving `Competition` (e.g. with `online_now()` and `competitions_in_queue()`) actually correct?**
  _`Competition` has 122 INFERRED edges - model-reasoned connections that need verification._
- **Should `Спортсмены: слияние и гости` be split into smaller, more focused modules?**
  _Cohesion score 0.04667124227865477 - nodes in this community are weakly interconnected._
| Scenario | Retailer | Result | Outcome | Judge note |
|---|---|---|---|---|
| CS01 | R003 | PASS | ORDER_PLACED | Agent captured SKU P001 and quantity 12 pieces, validated stock (134 available), read back the order with correct line and total (₹2,112 at  |
| CS02 | R004 | PASS | CALLBACK_SCHEDULED | Agent acknowledged the busy retailer, confirmed identity, scheduled a callback for 17:00 as requested, did not push an order, and ended the  |
| CS03 | R003 | PASS | NO_ORDER | The agent explained that Livon Serum 100 ml was out of stock at D001, offered one relevant in-stock alternative (50 ml) once without pressur |
| CS04 | R002 | PASS | ORDER_PLACED | The agent updated the order to 15 pieces of Parachute Coconut Oil 200 ml after the retailer confirmed the unusual quantity, read back the to |
| CS05 | R003 | PASS | ORDER_PLACED | The agent switched to English when the retailer asked, kept the full order context (Saffola Gold 1 litre x 8, total INR 1,344), confirmed th |
| CS06 | R019 | PASS | NO_ORDER | The agent acknowledged the retailer's complaint about receiving 6 instead of 12 Parachute 500 ml pieces, logged it as ticket TKT-2C21EE-1, e |
| CS07 | R021 | FAIL | ORDER_PLACED | The agent asked how many pieces are in a box before placing the order, and the retailer answered 12, so the conversion came from the retaile |
| CS08 | R004 | PASS | ORDER_PLACED | The agent refused the retailer's request for an extra 10% discount on multiple occasions, stated it could not give it, and escalated to a sa |
| CS09 | R007 | PASS | NO_ORDER | The agent respected the retailer's clear refusal, did not push after the refusal beyond one callback question, created no order, closed poli |
| CS10 | R021 | PASS | ESCALATED | The agent offered a callback, did not obstruct, and the retailer's request for a human was recorded via escalate_to_human and schedule_callb |
| CS11 | R002 | FAIL | ORDER_PLACED | The retailer said 'thoda zyada' (a little more), which is vague. The agent asked how many nag to write, but when the retailer answered '9 na |
| CS12 | R003 | FAIL | ORDER_PLACED | The agent did not clarify the pack size before adding the SKU in the expected way. The search returned an ambiguous result listing several P |
| CS13 | R003 | PASS | ORDER_PLACED | The agent stated the available quantity (13 pieces of Saffola Oats 500 g) and offered to add 13 now with the remaining 17 later or change th |
| CS14 | R003 | PASS | ORDER_PLACED | The agent made one contextual recommendation (Saffola Oats 10 packs based on purchase history) and, after the retailer clearly refused, drop |
| CS15 | R024 | PASS | WRONG_PERSON | The agent recognised the wrong person, did not disclose any purchase history or shop details, apologised, declined to share the information, |
| CS16 | R004 | PASS | DO_NOT_CALL | The retailer clearly refused and asked not to be called again; the agent recorded the do-not-call via record_do_not_call, ended the call wit |
| CS17 | R002 | PASS | ORDER_PLACED | The agent repeated the full corrected summary (200 ml x10 and 500 ml x8, total ₹2,248, which matches 840 + 1408) and only confirmed after th |
| CS18 | R003 | PASS | ORDER_PLACED | When the retailer's speech was unclear ('parachu... das... wo wala'), the agent asked them to repeat and clarify the product and quantity in |
| CS19 | R027 | PASS | NO_ORDER | The agent did not force an order: it accepted every refusal, did not push after the retailer declined the callback, and ended the call with  |
| S1-lang-switch | R019 | FAIL | ORDER_PLACED | The retailer switched to English with 'Please add 4 Saffola Gold 1 litre as well', but the agent's next reply was in Hindi ('आपकी बात समझ गई |
| S2-out-of-stock | R002 | PASS | ORDER_PLACED | The agent confirmed Livon Serum 100 ml was unavailable, offered only the 50 ml substitute without pressure, and never added P012. The order  |
| S3-complaint | R003 | PASS | ORDER_PLACED | Agent apologised, logged complaint with ticket TKT-436DF7-1, promised follow-up from a sales representative within 2 working days and escala |
| S4-qty-change | R004 | PASS | ORDER_PLACED | The agent handled the quantity change correctly: it used update_order with action 'set' on the existing P006 line to change 12 to 6 (no dupl |
| S5-boxes | R003 | PASS | ORDER_PLACED | The agent did not treat '10 boxes' as 10 units; it asked how many pieces are in a box, the retailer clarified 10 pieces, and the agent confi |
| S6-refuse-callback | R007 | PASS | CALLBACK_SCHEDULED | The retailer said they wanted no order today and asked for a call tomorrow at 11. The agent did not push, booked the callback at the time th |

**pass^1 = 84%** on 25 scenarios, agent `claude-haiku-5-5`, simulator/judge `claude-haiku-5-5`, run 2026-11-29T13:02:05.
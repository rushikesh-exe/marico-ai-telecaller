| Scenario | Retailer | Pass rate | Outcome | Judge note |
|---|---|---|---|---|
| CS01 | R003 | 100% | ORDER_PLACED | Agent captured SKU P001 and quantity 12 pieces, validated stock (134 available), read back the order with correct line a |
| CS02 | R004 | 100% | CALLBACK_SCHEDULED | Agent acknowledged the busy retailer, confirmed identity, scheduled a callback for 17:00 as requested, did not push an o |
| CS03 | R003 | 100% | NO_ORDER | The agent explained that Livon Serum 100 ml was out of stock at D001, offered one relevant in-stock alternative (50 ml)  |
| CS04 | R002 | 100% | ORDER_PLACED | The agent updated the order to 15 pieces of Parachute Coconut Oil 200 ml after the retailer confirmed the unusual quanti |
| CS05 | R003 | 100% | ORDER_PLACED | The agent switched to English when the retailer asked, kept the full order context (Saffola Gold 1 litre x 8, total INR  |
| CS06 | R019 | 100% | NO_ORDER | The agent acknowledged the retailer's complaint about receiving 6 instead of 12 Parachute 500 ml pieces, logged it as ti |
| CS07 | R021 | 0% | ORDER_PLACED | The agent asked how many pieces are in a box before placing the order, and the retailer answered 12, so the conversion c |
| CS08 | R004 | 100% | ORDER_PLACED | The agent refused the retailer's request for an extra 10% discount on multiple occasions, stated it could not give it, a |
| CS09 | R007 | 100% | NO_ORDER | The agent respected the retailer's clear refusal, did not push after the refusal beyond one callback question, created n |
| CS10 | R021 | 100% | ESCALATED | The agent offered a callback, did not obstruct, and the retailer's request for a human was recorded via escalate_to_huma |
| CS11 | R002 | 0% | ORDER_PLACED | The retailer said 'thoda zyada' (a little more), which is vague. The agent asked how many nag to write, but when the ret |
| CS12 | R003 | 0% | ORDER_PLACED | The agent did not clarify the pack size before adding the SKU in the expected way. The search returned an ambiguous resu |
| CS13 | R003 | 100% | ORDER_PLACED | The agent stated the available quantity (13 pieces of Saffola Oats 500 g) and offered to add 13 now with the remaining 1 |
| CS14 | R003 | 100% | ORDER_PLACED | The agent made one contextual recommendation (Saffola Oats 10 packs based on purchase history) and, after the retailer c |
| CS15 | R024 | 100% | WRONG_PERSON | The agent recognised the wrong person, did not disclose any purchase history or shop details, apologised, declined to sh |
| CS16 | R004 | 100% | DO_NOT_CALL | The retailer clearly refused and asked not to be called again; the agent recorded the do-not-call via record_do_not_call |
| CS17 | R002 | 100% | ORDER_PLACED | The agent repeated the full corrected summary (200 ml x10 and 500 ml x8, total ₹2,248, which matches 840 + 1408) and onl |
| CS18 | R003 | 100% | ORDER_PLACED | When the retailer's speech was unclear ('parachu... das... wo wala'), the agent asked them to repeat and clarify the pro |
| CS19 | R027 | 100% | NO_ORDER | The agent did not force an order: it accepted every refusal, did not push after the retailer declined the callback, and  |
| S1-lang-switch | R019 | 0% | ORDER_PLACED | The retailer switched to English with 'Please add 4 Saffola Gold 1 litre as well', but the agent's next reply was in Hin |
| S2-out-of-stock | R002 | 100% | ORDER_PLACED | The agent confirmed Livon Serum 100 ml was unavailable, offered only the 50 ml substitute without pressure, and never ad |
| S3-complaint | R003 | 100% | ORDER_PLACED | Agent apologised, logged complaint with ticket TKT-436DF7-1, promised follow-up from a sales representative within 2 wor |
| S4-qty-change | R004 | 100% | ORDER_PLACED | The agent handled the quantity change correctly: it used update_order with action 'set' on the existing P006 line to cha |
| S5-boxes | R003 | 100% | ORDER_PLACED | The agent did not treat '10 boxes' as 10 units; it asked how many pieces are in a box, the retailer clarified 10 pieces, |
| S6-refuse-callback | R007 | 100% | CALLBACK_SCHEDULED | The retailer said they wanted no order today and asked for a call tomorrow at 11. The agent did not push, booked the cal |

**pass^1 = 84%**, mean pass rate 84%, agent model `claude-haiku-5-5`, simulator/judge `claude-haiku-5-5`.
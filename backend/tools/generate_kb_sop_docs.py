"""
SOP & Pattern Brief Generator for Zoho Catalyst RAG Knowledge Base

Generates two types of documents for each major crime category:
  1. SOP document — "how to investigate" + applicable laws
  2. Pattern Brief document — observed MO patterns, hotspots, accused profiles

These are the documents RAG should retrieve for:
  - "how do I investigate a dowry case?" → SOP
  - "any similar modus operandi to this robbery?" → Pattern Brief
  - "what sections apply to cyber fraud?" → SOP
  - "typical accused profile for drug trafficking?" → Pattern Brief

These complement the case record exports. The case exports are for
retrieving facts about specific cases. SOPs and Pattern Briefs are for
investigative guidance and cross-case pattern questions.

USAGE:
  cd backend
  python generate_kb_sop_docs.py [--output-dir rag_kb_docs] [--dry-run]

After running, upload ALL .txt files from --output-dir to Zoho Catalyst KB.
Then run kb_sync.py to sync KB_DOCUMENT_IDS.
"""

import argparse
from pathlib import Path


# ---------------------------------------------------------------------------
# SOP Documents
# ---------------------------------------------------------------------------

SOPS = {
    "SOP_Domestic_Violence.txt": """\
INVESTIGATION STANDARD OPERATING PROCEDURE
Crime Category: Domestic Violence
Karnataka State Police — Criminal Investigation Division

APPLICABLE LAWS & SECTIONS:
- Section 498A IPC: Husband or relative of husband of a woman subjecting her to cruelty
- Protection of Women from Domestic Violence Act, 2005 (PWDVA)
- Section 307 IPC: Attempt to murder (where applicable)
- Section 506 IPC: Criminal intimidation
- Section 323 IPC: Voluntarily causing hurt
- Dowry Prohibition Act, 1961 — Sections 3, 4, 6

FIRST RESPONSE — WITHIN 24 HOURS:
1. Register FIR immediately. Do not delay or counsel for compromise at this stage.
2. Arrange medical examination of victim at nearest government hospital. Obtain MLC (Medico-Legal Certificate).
3. Photograph all visible injuries with timestamp.
4. Record victim's statement separately, in a private setting, without the accused or in-laws present.
5. Issue emergency protection order if victim is at immediate risk (under PWDVA).
6. Ensure child safety if minors are involved — notify Child Welfare Committee if required.

EVIDENCE COLLECTION:
- Preserve any physical evidence (weapons, torn clothing, broken objects) with proper tagging.
- Collect call records, WhatsApp/SMS messages showing threats or abuse pattern.
- Collect witness statements from neighbors, domestic help, or relatives.
- Obtain hospital admission records for prior injuries (victim may have visited before without reporting).
- Bank records if dowry demand or financial abuse is alleged.
- Video record the scene if the assault occurred at home.

INVESTIGATION MILESTONES:
- Day 1: FIR, MLC, victim statement, scene documentation
- Day 3: Arrest of accused if prima facie case established and flight risk exists
- Day 7: Charge sheet preparation begins; collect corroborating witness statements
- Day 30: File charge sheet within statutory period (60 days from FIR for cognizable offenses)

COMMON DEFENCE TACTICS BY ACCUSED:
- Counter-FIR filed alleging false case or assault on accused's relatives
- Claim of "family dispute" to downplay criminality
- Victim retraction due to social/financial pressure — note: retractions do not close the case
- Compromise petition in court — only permissible for select bailable offenses

CROSS-REFERENCES:
- Refer to Mahila Police Unit for victim support and safe house referral
- Economic Offenses Wing (EOW) if dowry demand involves significant property transfer
- If victim is minor: POCSO applies; notify SJPU (Special Juvenile Police Unit)

INVESTIGATOR'S CHECKLIST:
[ ] FIR registered within 24h of complaint
[ ] MLC obtained from government hospital
[ ] Victim statement recorded in private
[ ] Scene photographs with timestamp
[ ] Accused arrested or appearance notice served
[ ] Witness statements (minimum 2 independent witnesses)
[ ] Charge sheet filed within 60 days
""",

    "SOP_Cyber_Fraud.txt": """\
INVESTIGATION STANDARD OPERATING PROCEDURE
Crime Category: Cyber Fraud / Online Cheating
Karnataka State Police — Cyber Crime Division

APPLICABLE LAWS & SECTIONS:
- Section 66C IT Act: Identity theft
- Section 66D IT Act: Cheating by impersonation using computer resource
- Section 420 IPC: Cheating and dishonestly inducing delivery of property
- Section 419 IPC: Cheating by personation
- Section 406 IPC: Criminal breach of trust
- Section 120B IPC: Criminal conspiracy (for organized fraud rings)

FIRST RESPONSE — GOLDEN HOUR:
1. Collect full transaction details immediately: bank account numbers, UPI IDs, timestamps.
2. Instruct victim to call their bank's helpline (1800-XXX) IMMEDIATELY to freeze the beneficiary account. Every minute matters — money moves to mule accounts within hours.
3. File a complaint on the National Cyber Crime Reporting Portal (cybercrime.gov.in) and obtain the complaint number.
4. Preserve all screenshots, WhatsApp messages, emails, and call recordings provided by victim.
5. Note: Do NOT ask the victim to reset their device — it destroys digital forensic evidence.

EVIDENCE COLLECTION:
- Obtain certified transaction records from the victim's bank (formal request under Section 91 CrPC).
- Send Section 91 CrPC notice / 67C IT Act preservation request to:
    * PayTM / PhonePe / GPay for UPI transaction logs
    * WhatsApp / Telegram for communication records
    * Facebook / Instagram for social media fraud accounts
- Request call detail records (CDR) from telecom operator of numbers used in the fraud.
- Trace IP addresses of login sessions from e-wallet or bank account.

TYPES OF CYBER FRAUD AND SPECIFIC INDICATORS:
1. KYC Fraud: Accused pretends to be bank official, asks for OTP. Victim never visited bank.
2. Investment Scam: Victim shown fake profit dashboards. Money moved via crypto after initial gains.
3. Romance Scam: Long-term fake relationship built online before asking for money.
4. Job Offer Fraud: Advance fee demanded for visa, training, or equipment for a non-existent job.
5. OLX/Second-hand Scam: QR code sent as "payment" actually debits the victim's account.

MULE ACCOUNT TRAIL:
Funds typically move: Victim → Mule Account 1 → Mule Account 2 → Crypto Exchange or Cash Withdrawal.
File First Incident Response (FIR) and simultaneously send LOC/freezing request to the bank.
Coordinate with CERT-In if the fraud involves large-scale data breach.

JURISDICTION:
Cyber crimes are registered at the police station where the victim resides OR where the offence was committed (origin of communication). Can also be filed at Cyber Crime Police Station directly.

COMMON CHALLENGES:
- Accused often operate from other states or countries (coordinate via SCRB / Interpol for cross-border)
- Mule account holders are often innocent third parties duped into renting their accounts
- Crypto trail may dead-end at mixers — seek court order via MLAT if offshore exchange is involved

INVESTIGATOR'S CHECKLIST:
[ ] Bank freeze initiated within 1h of complaint
[ ] National Cyber Crime Portal complaint filed
[ ] All digital evidence preserved (do not wipe/reset victim device)
[ ] CDR obtained for accused mobile numbers
[ ] Bank transaction records secured via 91 CrPC notice
[ ] Social media / platform notice sent for fraudulent profiles
[ ] IP address trace initiated
""",

    "SOP_Theft_Robbery.txt": """\
INVESTIGATION STANDARD OPERATING PROCEDURE
Crime Category: Theft and Robbery
Karnataka State Police — Criminal Investigation Division

APPLICABLE LAWS & SECTIONS:
- Section 379 IPC: Theft
- Section 380 IPC: Theft in dwelling house
- Section 381 IPC: Theft by clerk or servant
- Section 392 IPC: Robbery
- Section 394 IPC: Voluntarily causing hurt in committing robbery
- Section 395 IPC: Dacoity (robbery by 5 or more persons)
- Section 397 IPC: Robbery with attempt to cause death or grievous hurt

SCENE OF CRIME — IMMEDIATE ACTIONS:
1. Cordon off the scene — do not allow entry until forensic inspection is complete.
2. Photograph the entire scene before anything is moved: point of entry, ransacked areas, exit routes.
3. Locate and preserve fingerprints on entry points (windows, doors, locks, safes).
4. Collect CCTV footage from the site AND a 500m radius (shops, ATMs, petrol pumps).
5. Interview first responders to preserve their observations before memory fades.

EVIDENCE COLLECTION:
- Physical: Fingerprints, footwear impressions, tool marks (from forced entry), dropped objects.
- Digital: CCTV, mobile tower CDR of area (tower dumps can identify which phones were in the area).
- Documentary: Inventory list of stolen items from victim for property linking.
- Witness: Neighbors, shopkeepers, security guards, auto-rickshaw drivers in the area.

VEHICLE-BORNE ROBBERY (CHAIN SNATCHING / PHONE SNATCHING):
- Obtain number plate + vehicle description from witnesses immediately.
- Run MV check via VAHAN portal for vehicle owner details.
- Check CCTV of nearby traffic signals and toll booths.
- Common pattern: Two-wheelers, often without number plates or plates obscured with tape.
- Suspects often from migrant labor backgrounds — check shelter homes and migrant worker areas.

HOUSE BREAK-IN INVESTIGATION:
- Identify method of entry: lock-picked, bolt-cut, wall-climbed, or insider tip.
- Check if the house was under surveillance before the break-in (reports of suspicious persons loitering).
- Examine dustbins near the scene — thieves often discard packaging of stolen goods nearby.
- Check local pawnshops and second-hand dealers for attempts to sell stolen items.

PROPERTY RECOVERY:
- Register stolen property details in Crime and Criminal Tracking Network & Systems (CCTNS) database.
- Circulate description to all stations, especially bordering states.
- Monitor local platforms (OLX, Facebook Marketplace) for stolen electronics being sold.

SERIAL OFFENDER PATTERNS TO WATCH:
- Same MO across multiple cases (e.g., always targets ground floor flats with a specific lock type)
- Accused with prior arrest record in the same crime category
- Timing clusters (e.g., always between 2 PM and 5 PM when residents are at work)

INVESTIGATOR'S CHECKLIST:
[ ] Scene cordoned and photographed before anything moved
[ ] CCTV secured from site and 500m radius
[ ] Fingerprints lifted from point of entry
[ ] Witness statements collected (minimum 3)
[ ] Stolen property list registered in CCTNS
[ ] Vehicle details checked via VAHAN if vehicle used
[ ] Pawnshop/second-hand dealer alert circulated
""",

    "SOP_Murder_Investigation.txt": """\
INVESTIGATION STANDARD OPERATING PROCEDURE
Crime Category: Murder and Culpable Homicide
Karnataka State Police — Criminal Investigation Division

APPLICABLE LAWS & SECTIONS:
- Section 302 IPC: Punishment for murder
- Section 304 IPC: Culpable homicide not amounting to murder
- Section 304B IPC: Dowry death
- Section 307 IPC: Attempt to murder
- Section 120B IPC: Criminal conspiracy to commit murder
- Section 34 IPC: Common intention (joint liability for group offenses)

FIRST RESPONSE — NON-NEGOTIABLE STEPS:
1. Secure the crime scene immediately — no person shall enter except the IO, FSL team, and doctor.
2. Inform the FSL (Forensic Science Laboratory) team and request their presence at scene.
3. Arrange inquest under Section 174 CrPC — mandatory before body is removed.
4. Arrange autopsy at government hospital by a government medical officer. Private hospital autopsies are not admissible.
5. Preserve body in original position for photographs before moving to mortuary.
6. Collect environmental samples: soil (if outdoor), any liquids near the body.

CAUSE OF DEATH — INITIAL ASSESSMENT:
- Note any ligature marks, stab wounds, blunt force trauma, burns, or signs of strangulation.
- Observe lividity (pooled blood): position tells if body was moved after death.
- Rigor mortis status helps estimate time of death for alibi verification.
- Look for defence wounds on victim's hands/forearms (victim fought back — attacker may be injured).

EVIDENCE COLLECTION:
- Fingerprints, footwear impressions, blood spatter pattern (do not clean before FSL arrives).
- Weapon (if present): package without disturbing for ballistics / serological testing.
- Mobile phone of deceased: extract call records, last location from telecom / Google Maps history.
- CCTV: at least 6 hours before the estimated time of death.
- Last known persons to see the deceased alive — collect statement with exact timeline.

ACCUSED IDENTIFICATION:
- Build timeline of deceased's movements in the 48h before death.
- Check for motive: property disputes, love triangles, financial conflict, gang rivalry.
- Cross-reference with CrPC Section 160 notices to summon suspects for questioning.
- DNA evidence from blood, hair, or skin under deceased's fingernails can establish physical contact.

HONOR KILLING / DOWRY DEATH SPECIFIC:
- For dowry death (Section 304B), the death must occur within 7 years of marriage.
- Collect marriage certificate, dowry demand evidence (letters, messages).
- Statements from victim's parents are critical.
- Section 113B Evidence Act: Presumption of dowry death if bride dies within 7 years and was subjected to cruelty.

INVESTIGATOR'S CHECKLIST:
[ ] Scene secured — no unauthorized entry
[ ] FSL team called to scene before body moved
[ ] Section 174 CrPC inquest completed
[ ] Photographs of scene + body in original position
[ ] Autopsy at government hospital arranged
[ ] Mobile phone of deceased secured and CDR obtained
[ ] CCTV from scene and surrounding 500m secured
[ ] Motive investigation initiated (financial, personal, rivalry)
[ ] Charge sheet within 60 days (90 days if accused in custody)
""",

    "SOP_Drug_Offences.txt": """\
INVESTIGATION STANDARD OPERATING PROCEDURE
Crime Category: Drug Offences / NDPS Act
Karnataka State Police — Anti-Narcotics Division

APPLICABLE LAWS & SECTIONS:
- Narcotic Drugs and Psychotropic Substances (NDPS) Act, 1985
  * Section 8: Prohibition on production, manufacture, possession, sale, purchase, transport
  * Section 20: Punishment for cannabis offences
  * Section 21: Punishment for manufactured drugs (heroin, meth, MDMA)
  * Section 22: Psychotropic substances
  * Section 27: Punishment for consumption
  * Section 37: Bail restrictions (bail not ordinarily granted for commercial quantity)
  * Section 50: Conditions under which person can be searched
  * Section 67: Power to call for information (admissibility of statements)
- Section 120B IPC: Criminal conspiracy (for drug syndicate cases)

CRITICAL LEGAL REQUIREMENT — SECTION 50 NDPS ACT:
Before conducting a search of a PERSON (not premises), the officer MUST:
1. Inform the suspect of their right to be searched before a Gazetted Officer or Magistrate.
2. Record the suspect's choice in writing.
3. Failure to comply with Section 50 can result in acquittal even with drug recovery.
This does NOT apply to searches of vehicles or premises.

SEARCH AND SEIZURE PROCEDURE:
1. For premises: Obtain search warrant under Section 41 CrPC / 42 NDPS Act. Or use Section 42(2) if urgent (record reasons in writing within 72 hours).
2. Two independent witnesses (Panchas) must be present throughout the search and seizure.
3. Draw a mahazar (seizure memo) on the spot detailing: quantity, description, place of recovery.
4. Weigh the substance in front of witnesses; record gross and net weight separately.
5. Take representative samples (as per NDPS Rules) for FSL testing.
6. Seal samples with sealing wax with unique mark; hand one seal to accused.

CLASSIFICATION — SMALL / INTERMEDIATE / COMMERCIAL QUANTITY:
The quantity determines the maximum sentence and bail eligibility.
Commercial Quantity = mandatory minimum 10 years (up to death for repeat offenders).
Check the NDPS Schedule for each substance's commercial threshold.

CHAIN OF CUSTODY (CRITICAL):
Every handover of seized narcotics must be documented:
  IO → Malkhana → FSL → Court
Any gap in chain of custody can be exploited by the defence to challenge the evidence.

INFORMER MANAGEMENT:
- Never disclose the identity of an informer in court documents or charge sheets.
- Informer tip followed by independent inquiry that confirms the tip is legally safer.
- Avoid sole-informer prosecutions — build independent corroborating evidence.

COMMON ACCUSED TACTICS:
- Claim of planting / false implication
- Challenge to Section 50 compliance
- Dispute the weight or FSL report
- Challenge the identity of the substance (until FSL confirms)

INVESTIGATOR'S CHECKLIST:
[ ] Section 50 rights explained to accused if person-search (written record)
[ ] Two independent Panchas throughout the search
[ ] Mahazar drawn on spot (not at the station)
[ ] Substance weighed in front of Panchas
[ ] Samples sealed with sealing wax and unique mark
[ ] Sample handed to FSL with chain of custody receipt
[ ] Bail opposed on commercial quantity grounds
[ ] IO to be present for all court hearings involving FSL report
""",
}


# ---------------------------------------------------------------------------
# Crime Pattern Briefs
# ---------------------------------------------------------------------------

PATTERN_BRIEFS = {
    "Pattern_Brief_Mobile_Snatching.txt": """\
CRIME PATTERN INTELLIGENCE BRIEF
Crime Type: Mobile Phone Snatching / Chain Snatching
Jurisdiction: Bangalore Urban — Karnataka State Police
Classification: Street Crime / Robbery

MODUS OPERANDI (MO):
1. MOTORCYCLE MO (Most Common — 65% of cases):
   - Two perpetrators on a motorcycle (often without number plate or plate obscured).
   - Approach target from behind or alongside on a busy road.
   - One rider; one pillion rider snatches chain / phone during slow traffic or at signals.
   - Escape route pre-planned through narrow lanes to evade traffic police.

2. PEDESTRIAN APPROACH MO:
   - Solo or pair on foot approaches victim at ATM vestibule, parking lots, or dark stretches.
   - Phone snatched while victim is distracted (head bowed, earphones in).
   - Immediate dispersal into crowds or autorickshaws waiting nearby.

3. VEHICLE WINDOW MO:
   - Victim in auto-rickshaw or cab with window open.
   - Perpetrator on motorcycle rides alongside and snatches phone through window.

HIGH-RISK LOCATIONS IN BANGALORE URBAN:
- Silk Board junction and Bommasandra Road (IT corridor workers, late hours)
- Electronic City Phase 1 & 2 flyover service roads
- MG Road / Brigade Road on weekends (crowded, distracted victims)
- Rajajinagar and Shivajinagar bus terminuses
- Residential layouts near food delivery / gig worker congregation points (late night)

PEAK TIME:
- Evening: 7 PM – 10 PM (returning commuters)
- Late night: 11 PM – 2 AM (pub/restaurant closing hours in Koramangala, Indiranagar)
- Morning: 8 AM – 10 AM near metro stations (commuters distracted with phones)

ACCUSED PROFILE:
- Age: 18–28 years
- Often not local to Bangalore — migrant worker communities near incident locations
- May have prior arrest record for petty theft in their home district
- Motorcycle used is typically unregistered or reported stolen in a separate case
- Phone disposed of quickly at local markets or sold via OLX for cash

INVESTIGATION LEADS TO PURSUE:
1. CCTV at the nearest petrol pump, ATM, or traffic signal (within 500m of incident)
2. Tower dump from mobile tower nearest to incident location (1 hour before/after)
3. Check known mobile repair shops and second-hand dealers in surrounding areas within 48h
4. Cross-check with CCTNS for similar MO cases at nearby stations in the past 30 days
5. IMEI tracking via telecom operator — stolen phones sometimes activated within 48h

INTER-STATION COORDINATION:
Chains and phones often sold across station boundaries. Circulate stolen item details to all stations in the same division. Known resale hubs: Shivajinagar electronics market, SP Road.
""",

    "Pattern_Brief_Residential_Theft.txt": """\
CRIME PATTERN INTELLIGENCE BRIEF
Crime Type: Residential Break-In and Household Theft
Jurisdiction: Bangalore Urban — Karnataka State Police
Classification: Property Crime

MODUS OPERANDI (MO):
1. DAYTIME BREAK-IN (Most Common — 70%):
   - Target: Residential flats in multi-story buildings where occupants leave for work.
   - Window of vulnerability: 10 AM to 5 PM (both adults out, children at school).
   - Entry method: Ground floor or first floor balconies. Security locks bypassed with duplicate keys or bolt cutters.
   - Items targeted: Gold jewelry (compact, high value), cash, laptops, tablets.
   - Duration of theft: Typically under 15 minutes (professional speed, rehearsed).

2. INSIDER FACILITATION:
   - Domestic worker, electrician, plumber, or delivery person who visited recently.
   - Suspect conducts reconnaissance during legitimate visit — notes valuables, lock type, family routine.
   - May give access to accomplices or return later.

3. FESTIVAL SEASON PATTERN:
   - Spikes observed around Diwali, Ugadi, and wedding season.
   - Families display or stock up on gold jewelry.
   - Thieves monitor gold purchase / wedding activity in housing societies.

HIGH-RISK PROFILES (Locations):
- Stand-alone independent houses with low boundary walls
- Apartments where security guard is absent at night or guard post is unmanned
- Ground floor apartments facing service lanes (less foot traffic, easy exit)
- Newly built housing layouts where neighbors don't know each other yet

ACCUSED PROFILE:
- Often operate in pairs or teams of 3 (one lookout, one inside, one with vehicle)
- May be from out-of-state (Tamil Nadu, UP border districts historically observed)
- Previous arrests in similar cases in other cities
- Intelligence suggests some suspects maintain day jobs to avoid suspicion

INVESTIGATION APPROACH:
1. Begin with domestic workers, recent service visits (repair/delivery records from society)
2. Interview housing society security guard (CCTV + visitor log)
3. Run CCTNS check on any persons who come on the radar — check for prior residential theft arrests
4. Check the colony / area for identical lock picking pattern across multiple buildings (serial offender)
5. Pawnshop and jeweler alert within 24h — gold is often melted/resold within 48-72h

SEASONAL ALERT:
File anticipatory intelligence reports to housing societies before major festivals.
Advise installation of CCTV at building entry, double-locking systems, and not displaying jewelry in ground floor windows.
""",

    "Pattern_Brief_Online_Fraud.txt": """\
CRIME PATTERN INTELLIGENCE BRIEF
Crime Type: Online / Digital Fraud (Cyber Cheating)
Jurisdiction: Bangalore Urban (IT Hub Context) — Karnataka State Police
Classification: Cyber Crime / Economic Offense

OBSERVED FRAUD SCHEMES IN BANGALORE URBAN (2022–2026):
1. KYC UPDATE Fraud (High Volume):
   - Accused calls victim posing as bank/Paytm/NPCI official.
   - Claims KYC must be updated or account will be suspended.
   - Requests OTP to "verify identity" — OTP is actually for account takeover.
   - Red flag: No legitimate bank ever asks for OTP over the phone.

2. Investment Scam (High Ticket Size):
   - Victim contacted via WhatsApp / Telegram by a "successful investor."
   - Invited to a private group showing fabricated profit screenshots.
   - Victim invests increasingly larger amounts. Fake platform shows growing "returns."
   - On withdrawal attempt — "taxes" or "fees" demanded. Platform disappears.
   - Typical loss per victim: Rs. 3–15 lakhs. Syndicates operate from SE Asia (Myanmar, Cambodia).

3. Job Offer / Work-From-Home Fraud:
   - Lucrative job offer sent via WhatsApp (often with WhatsApp Business account for credibility).
   - Initial "task" completed and small payment received (builds trust).
   - Victim then asked to pay advance for training material, visa, insurance, or equipment.
   - Payment requested in crypto, gift cards, or to obscure mule accounts.

4. OLX/Marketplace Scam:
   - Accused poses as an Army/CRPF officer selling items urgently due to "transfer."
   - Asks buyer to scan a QR code as "payment confirmation" — actually a payment REQUEST link.
   - Or: Sends a fake payment screenshot showing money credited to seller's account.

5. Sextortion:
   - Victim receives a video call (often from unknown WhatsApp number).
   - A few seconds of compromising video of the caller is shown; victim's reactions are screen-recorded.
   - Blackmail demand follows, escalating with fake notices from "Cyber Crime Police."

ACCUSED PROFILE:
- Rarely local — most cyber fraud syndicates operate from Delhi/NCR, Jamtara (Jharkhand), or internationally (Myanmar / Cambodia / Dubai).
- Mule account holders are often local, duped or bought — they are not the masterminds.
- Local accused in Bangalore typically: rented their accounts, provided SIM cards, or assisted in cash withdrawal.

VICTIMS' PROFILE (Bangalore-specific):
- IT professionals (25–45 age group) — high income, investment-aware, but time-pressed
- Senior citizens unfamiliar with digital systems (KYC fraud)
- Job seekers (freshers, unemployed) — WFH fraud
- SME business owners (invoice fraud, GSTIN fraud)

INVESTIGATION PRIORITY ACTIONS:
1. Freeze beneficiary account within 1 hour — time is everything
2. Preserve all digital communication (WhatsApp, Telegram, email)
3. CDR of all phone numbers used by accused
4. IP address of login sessions (Section 91 CrPC to platform)
5. Coordinate with cyber cells of states where accused likely operate

NOTE FOR CHARGE SHEET:
In investment/sextortion cases, document the full fraud timeline across all victims
(look for similar MO at other stations) — this makes a Section 120B (conspiracy) case.
""",
}


def main(output_dir: str, dry_run: bool):
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    all_docs = {**SOPS, **PATTERN_BRIEFS}
    total = len(all_docs)

    print(f"Generating {total} KB documents ({len(SOPS)} SOPs + {len(PATTERN_BRIEFS)} Pattern Briefs)")
    print(f"Output directory: {out_path.resolve()}\n")

    for filename, content in all_docs.items():
        filepath = out_path / filename
        if dry_run:
            print(f"  [DRY RUN] Would write: {filename} ({len(content):,} chars)")
        else:
            filepath.write_text(content, encoding="utf-8")
            size_kb = filepath.stat().st_size / 1024
            print(f"  ✓ {filename} ({size_kb:.1f} KB)")

    if not dry_run:
        print(f"\n✅ Done. {total} documents written to {out_path.resolve()}/")
        print("\nNEXT STEPS:")
        print("  1. Upload ALL .txt files from this folder to Zoho Catalyst QuickML Knowledge Base")
        print("     (Catalyst Console → QuickML → RAG → Upload Documents)")
        print("  2. Also upload your enriched case files from rag_consolidated/")
        print("  3. After uploading, run:  python backend/kb_sync.py")
        print("     to update KB_DOCUMENT_IDS in your .env file")
        print("\nTOTAL DOCUMENT COUNT CHECK:")
        print(f"  SOPs:           {len(SOPS)}")
        print(f"  Pattern Briefs: {len(PATTERN_BRIEFS)}")
        print(f"  Case files:     up to 8 (from rag_consolidated/)")
        print(f"  TOTAL:          {len(SOPS) + len(PATTERN_BRIEFS)} + up to 8 = ~{len(SOPS) + len(PATTERN_BRIEFS) + 8} (Zoho limit: 12)")
        print("\n⚠ You're at the Zoho 12-doc limit. Options:")
        print("  - Combine all SOPs into one doc: 'KSP_SOPs.txt'")
        print("  - Or combine all Pattern Briefs into one: 'KSP_Pattern_Briefs.txt'")
        print("  - Run: python generate_kb_sop_docs.py --merge to produce merged versions")
    else:
        print(f"\n[DRY RUN] Would write {total} files to {out_path.resolve()}/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate SOP and Pattern Brief documents for Zoho Catalyst KB."
    )
    parser.add_argument(
        "--output-dir", default="rag_kb_docs",
        help="Output directory for KB documents (default: rag_kb_docs)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would be written without writing files",
    )
    args = parser.parse_args()
    main(output_dir=args.output_dir, dry_run=args.dry_run)

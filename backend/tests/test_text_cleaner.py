"""Unit tests for the OCR text cleaning module."""

from services.text_cleaner import CleaningOptions, clean_ocr_text


SAMPLE_NOISY_DEED = """=== INDIAN NON-JUDICIAL STAMP ===
भारतीय गैर न्यायिक
सत्यमेव जयते
e-Stamp Certificate No: IN-KA98234109823411W
Sub-Registrar Office, Indiranagar, Bengaluru | Page 1 of 3
--------------------------------------------------
SALE DEED (विक्रय पत्र)
Scanned by CamScanner

Registration No: BLR-IND-2024-004512
Date of Execution: 14/05/2024
Date of Registration: 15/05/2024
Stamp Duty Paid: Rs. 3,75,000.00
Registration Fee: Rs. 75,000.00

VENDOR: Mr. Rajesh Kumar Sharma, S/o Late Shri Mohan Lal Sharma, aged 54 years, residing at No. 42, 3rd Cross, Indiranagar, Bengaluru - 560038. PAN: ABCDE1234F
VENDOR: Mr. Rajesh Kumar Sharma, S/o Late Shri Mohan Lal Sharma, aged 54 years, residing at No. 42, 3rd Cross, Indiranagar, Bengaluru - 560038. PAN: ABCDE1234F

VENDEE: Mrs. Priya Nair, W/o Mr. Arvind Nair, aged 39 years, residing at Flat 204, Green Meadows, Koramangala, Bengaluru - 560034. PAN: PQRSX6789K

--- 1 ---
Page 2 of 3
Sub-Registrar Office, Indiranagar, Bengaluru | Page 2 of 3
केवल कार्यालय प्रयोग हेतु
~~~~ ^ ¬ § ¶

WHEREAS the Vendor is the absolute and lawful owner of the residential plot bearing Plot No. 18, Survey No. 112/4, Khata No. 458, situated at Whitefield Village, Krishnarajapuram Hobli, Bengaluru East Taluk, measuring 2400 sq.ft.
WHEREAS the Vendor is the absolute and lawful owner of the residential plot bearing Plot No. 18, Survey No. 112/4, Khata No. 458, situated at Whitefield Village, Krishnarajapuram Hobli, Bengaluru East Taluk, measuring 2400 sq.ft.

1. The total sale consideration agreed between the parties is Rs. 75,00,000.00 (Rupees Seventy Five Lakhs Only), paid via RTGS UTR No. HDFC20240514998877 dated 14/05/2024.
2. The property is free from all encumbrances, liens, mortgages, and charges of any kind whatsoever.

Sub-Registrar Office, Indiranagar, Bengaluru | Page 3 of 3
पृष्ठ संख्या 3 / 3
BOUNDARIES:
North: 30 feet wide road
South: Plot No. 19
East: Plot No. 17
West: Private Layout Property

Witness 1: Mr. Suresh Rao, R/o Malleswaram, Bengaluru
Witness 2: Ms. Kavita Verma, R/o Jayanagar, Bengaluru
"""


def test_preserves_all_meaningful_legal_information():
    result = clean_ocr_text(SAMPLE_NOISY_DEED)
    cleaned = result["cleaned_text"]

    # Names, IDs, dates, reg numbers, addresses, amounts, boundaries, clauses MUST remain intact
    must_keep = [
        "IN-KA98234109823411W",
        "SALE DEED",
        "BLR-IND-2024-004512",
        "14/05/2024",
        "15/05/2024",
        "Rs. 3,75,000.00",
        "Rs. 75,000.00",
        "Rajesh Kumar Sharma",
        "ABCDE1234F",
        "Priya Nair",
        "PQRSX6789K",
        "Plot No. 18",
        "Survey No. 112/4",
        "Khata No. 458",
        "2400 sq.ft.",
        "Rs. 75,00,000.00",
        "Rupees Seventy Five Lakhs Only",
        "HDFC20240514998877",
        "free from all encumbrances",
        "North: 30 feet wide road",
        "South: Plot No. 19",
        "East: Plot No. 17",
        "West: Private Layout Property",
        "Suresh Rao",
        "Kavita Verma",
    ]
    for item in must_keep:
        assert item in cleaned, f"Expected legal detail missing after cleaning: {item}"


def test_removes_noise_duplicates_page_numbers_and_unwanted_hindi():
    result = clean_ocr_text(SAMPLE_NOISY_DEED)
    cleaned = result["cleaned_text"]
    stats = result["stats"]

    assert "सत्यमेव जयते" not in cleaned
    assert "( )" not in cleaned
    assert "()" not in cleaned
    assert "भारतीय गैर न्यायिक" not in cleaned
    assert "केवल कार्यालय प्रयोग हेतु" not in cleaned
    assert "पृष्ठ संख्या 3 / 3" not in cleaned
    assert "Scanned by CamScanner" not in cleaned
    assert "Page 1 of 3" not in cleaned
    assert "Page 2 of 3" not in cleaned
    assert "Page 3 of 3" not in cleaned
    assert "--- 1 ---" not in cleaned
    assert "~~~~" not in cleaned
    assert "§" not in cleaned

    # Duplicate vendor & whereas should appear only once
    assert cleaned.count("Rajesh Kumar Sharma") == 1
    assert cleaned.count("WHEREAS the Vendor is the absolute and lawful owner") == 1

    # Repeated Sub-Registrar header (pure office chrome) removed completely on pages 2..N (and when keep_first is on, pure chrome drops all!)
    assert cleaned.count("Sub-Registrar Office, Indiranagar, Bengaluru") == 0

    assert stats["characters_removed"] > 0
    assert stats["cleaned_char_count"] < stats["original_char_count"]
    assert stats["removed_hindi_items"] >= 4
    assert stats["removed_page_numbers"] >= 3
    assert stats["removed_duplicate_lines"] >= 2
    assert stats["removed_headers_footers"] >= 2


def test_smart_hindi_mode_preserves_substantive_hindi_clause():
    text = (
        "सत्यमेव जयते\n"
        "यह विक्रय पत्र दिनांक 10/05/2024 को श्री राम प्रसाद एवं श्री श्याम लाल के मध्य निष्पादित किया गया है।\n"
        "SALE DEED\n"
    )
    result = clean_ocr_text(text, CleaningOptions(hindi_mode="smart"))
    assert "सत्यमेव जयते" not in result["cleaned_text"]
    assert "श्री राम प्रसाद" in result["cleaned_text"]
    assert result["stats"]["preserved_hindi_lines"] == 1


def test_preserve_hindi_mode_keeps_all_hindi():
    text = "सत्यमेव जयते\nSALE DEED\n"
    result = clean_ocr_text(text, CleaningOptions(hindi_mode="preserve"))
    assert "सत्यमेव जयते" in result["cleaned_text"]


def test_all_hindi_mode_strips_hindi_but_keeps_numbers_and_english():
    text = "सत्यमेव जयते\nपंजीकरण संख्या: BLR-2024-99\nSALE DEED\n"
    result = clean_ocr_text(text, CleaningOptions(hindi_mode="all_hindi"))
    assert "सत्यमेव" not in result["cleaned_text"]
    assert "BLR-2024-99" in result["cleaned_text"]
    assert "SALE DEED" in result["cleaned_text"]


def test_empty_input():
    result = clean_ocr_text("   \n\n  ")
    assert result["cleaned_text"] == ""
    assert result["stats"]["cleaned_char_count"] == 0
    assert result["stats"]["characters_removed"] == 0


def test_does_not_deduplicate_different_plot_numbers():
    text = "Plot No. 12 measuring 1200 sq.ft.\nPlot No. 13 measuring 1200 sq.ft.\n"
    result = clean_ocr_text(text)
    assert "Plot No. 12" in result["cleaned_text"]
    assert "Plot No. 13" in result["cleaned_text"]


def test_preserves_currency_email_and_dates():
    text = "Consideration: ₹45,50,000.00 ($55,000) @ 12% GST | contact@legal.in | 01/02/2025"
    result = clean_ocr_text(text)
    for token in ["₹45,50,000.00", "$55,000", "12%", "contact@legal.in", "01/02/2025"]:
        assert token in result["cleaned_text"]


def test_removes_single_occurrence_unnecessary_headers_and_footers():
    text = (
        "INDIA NON-JUDICIAL E-STAMP\n"
        "For Official Use Only\n"
        "Printed on: 14/05/2024 10:30 AM\n"
        "Website: https://registration.example.gov.in\n"
        "e-Stamp Certificate No: IN-KA98234109823411W\n"
        "Registration No: BLR-2024-1234\n"
        "VENDOR: Mr. Rajesh Kumar, aged 54 years, residing at Bengaluru\n"
        "Computer generated copy, no signature required\n"
        "Continued on next page\n"
    )
    result = clean_ocr_text(text)
    cleaned = result["cleaned_text"]

    assert "INDIA NON-JUDICIAL E-STAMP" not in cleaned
    assert "For Official Use Only" not in cleaned
    assert "Printed on:" not in cleaned
    assert "Website: https://registration.example.gov.in" not in cleaned
    assert "Computer generated copy" not in cleaned
    assert "Continued on next page" not in cleaned

    # Meaningful certificate/registration/party details MUST stay preserved
    assert "IN-KA98234109823411W" in cleaned
    assert "BLR-2024-1234" in cleaned
    assert "Mr. Rajesh Kumar" in cleaned
    assert result["stats"]["removed_headers_footers"] >= 5


def test_removes_transaction_notes_unrelated_5000_and_stray_hindi_preserves_tamil_and_sale_amount():
    raw = (
        "SALE DEED - விற்பனைப் பத்திரம் (विक्रय पत्र)\n"
        "क म अ\n"
        "Transaction Note: Online portal fee recorded\n"
        "₹5,000\n"
        "Bank Charge: ₹5,000 (unrelated portal fee)\n"
        "Seller Name: Mr. Karthik Sundaram\n"
        "Buyer Name: Mrs. Meenakshi Raman\n"
        "Document Number: CHN-ADY-2024-008742\n"
        "Registration Date: 18/06/2024\n"
        "Sale Amount: ₹85,00,000.00 | Convenience Fee: ₹5,000\n"
        "Property Location: Plot No. 27, Sholinganallur, Chennai\n"
        "Survey Number: 342/2A\n"
        "Property Extent: 2,400 sq.ft.\n"
        "Boundaries:\nNorth: 30 ft Road\nSouth: Plot No. 28\n"
        "Previous Owner: Late Shri Sundaram Iyer\n"
        "Current Owner: Mrs. Meenakshi Raman\n"
        "Possession Details: Handed over on 18/06/2024\n"
    )
    result = clean_ocr_text(raw)
    cleaned = result["cleaned_text"]

    # Unwanted noise MUST be removed
    assert "विक्रय पत्र" not in cleaned
    assert "क म अ" not in cleaned
    assert "Transaction Note:" not in cleaned
    assert "Bank Charge:" not in cleaned
    assert "Convenience Fee:" not in cleaned
    assert "₹5,000" not in cleaned

    # Tamil & all Sale Deed legal fields MUST be preserved verbatim
    for must_keep in [
        "விற்பனைப் பத்திரம்",
        "Mr. Karthik Sundaram",
        "Mrs. Meenakshi Raman",
        "CHN-ADY-2024-008742",
        "18/06/2024",
        "₹85,00,000.00",
        "Plot No. 27, Sholinganallur, Chennai",
        "342/2A",
        "2,400 sq.ft.",
        "Previous Owner: Late Shri Sundaram Iyer",
        "Current Owner: Mrs. Meenakshi Raman",
        "Possession Details: Handed over on 18/06/2024",
    ]:
        assert must_keep in cleaned, f"Missing Sale Deed detail: {must_keep}"

    assert result["stats"]["removed_transaction_notes"] >= 1
    assert result["stats"]["removed_irrelevant_amounts"] >= 2


def test_preserves_5000_when_it_is_the_actual_sale_amount():
    raw = (
        "SALE DEED\n"
        "Sale Amount:\n"
        "₹5,000\n"
        "Total Consideration: ₹5,000\n"
        "Transaction Note: Portal convenience charge\n"
        "₹5,000\n"
    )
    result = clean_ocr_text(raw)
    cleaned = result["cleaned_text"]

    assert "Sale Amount:" in cleaned
    assert "Total Consideration: ₹5,000" in cleaned
    # The ₹5,000 directly after Sale Amount MUST remain, while the ₹5,000 under Transaction Note is removed
    assert cleaned.count("₹5,000") == 2
    assert "Transaction Note:" not in cleaned


def test_preserves_all_gift_deed_tamil_and_legal_details():
    raw = (
        "GIFT DEED - தானப் பத்திரம் (दान पत्र)\n"
        "अ य र\n"
        "Service Charge: ₹5,000\n"
        "Transaction Status: Completed\n"
        "Donor Name: Mr. Narayanan Venkat\n"
        "Donee Name: Ms. Lakshmi Narayanan\n"
        "Relationship: Father and Daughter\n"
        "Gift Details: Voluntary gift out of natural love and affection\n"
        "Document Number: CHN-ANN-2024-003219\n"
        "Registration Date: 09/07/2024\n"
        "Survey Number: 118/4B\n"
        "Property Extent: 1,800 sq.ft.\n"
        "Boundaries: North 24 ft Road\n"
        "Acceptance: Accepted voluntarily on 09/07/2024\n"
        "Ownership Transfer: Absolute title transferred to Donee\n"
        "Revocation Clause: Irrevocable under any circumstances\n"
    )
    result = clean_ocr_text(raw)
    cleaned = result["cleaned_text"]

    assert "दान पत्र" not in cleaned
    assert "अ य र" not in cleaned
    assert "Service Charge:" not in cleaned
    assert "₹5,000" not in cleaned
    assert "Transaction Status:" not in cleaned

    for must_keep in [
        "தானப் பத்திரம்",
        "Mr. Narayanan Venkat",
        "Ms. Lakshmi Narayanan",
        "Father and Daughter",
        "Voluntary gift out of natural love and affection",
        "CHN-ANN-2024-003219",
        "09/07/2024",
        "118/4B",
        "1,800 sq.ft.",
        "Acceptance:",
        "Ownership Transfer:",
        "Revocation Clause:",
    ]:
        assert must_keep in cleaned, f"Missing Gift Deed detail: {must_keep}"


def test_multipage_deed_removes_repeated_headers_footers_timestamps_and_txn_blocks():
    multipage_deed = (
        "SALE DEED - விற்பனைப் பத்திரம்\n"
        "Government of Tamil Nadu\n"
        "Department of Registration\n"
        "Sub-Registrar Office, Adyar, Chennai\n"
        "Document Number: CHN-ADY-2024-008742\n"
        "Doc Ref: APP-2024-9901 | Page 1 of 4\n"
        "क म अ\n"
        "----------------------------------------\n"
        "Seller Name: Mr. Karthik Sundaram, S/o Late Shri Sundaram Iyer, aged 52 years, residing at Adyar, Chennai - 600020.\n"
        "Buyer Name: Mrs. Meenakshi Raman, W/o Mr. Raman Krishnan, aged 38 years, residing at Velachery, Chennai - 600042.\n"
        "Registration Date: 18/06/2024\n"
        "Printed by Portal | Date: 18/06/2024 10:15:01 | Page 1 of 4\n"
        "TNREGINET Online Copy - Not for legal use\n"
        "\f"
        "SALE DEED - விற்பனைப் பத்திரம்\n"
        "Government of Tamil Nadu\n"
        "Sub-Registrar Office, Adyar, Chennai\n"
        "Document Number: CHN-ADY-2024-008742\n"
        "Doc Ref: APP-2024-9901 | Page 2 of 4\n"
        "--- 2 ---\n"
        "Sale Amount: ₹85,00,000.00 (Rupees Eighty Five Lakhs Only)\n"
        "Previous Owner: Late Shri Sundaram Iyer (Doc No. 2145/1998 dated 12/04/1998).\n"
        "Current Owner: Mrs. Meenakshi Raman.\n"
        "Payment Processing Details:\n"
        "₹5,000\n"
        "Txn ID: TXN88299100\n"
        "Status: Completed\n"
        "Mode: Net Banking Convenience Fee\n"
        "Printed by Portal | Date: 18/06/2024 10:15:04 | Page 2 of 4\n"
        "TNREGINET Online Copy - Not for legal use\n"
        "\f"
        "SALE DEED - விற்பனைப் பத்திரம்\n"
        "Government of Tamil Nadu\n"
        "Sub-Registrar Office, Adyar, Chennai\n"
        "Document Number: CHN-ADY-2024-008742\n"
        "Doc Ref: APP-2024-9901 | Page 3 of 4\n"
        "பக்கம் 3 / 4\n"
        "Property Location: Plot No. 27, Bharathi Nagar, Sholinganallur, Chennai - 600119\n"
        "Survey Number: 342/2A\n"
        "Property Extent: 2,400 sq.ft.\n"
        "Boundaries:\n"
        "North: 30 feet Corporation Road\n"
        "South: Plot No. 28\n"
        "East: Plot No. 26\n"
        "West: Survey No. 342/1\n"
        "Transaction Note: An amount of ₹5,000 was debited towards portal service charge.\n"
        "Printed by Portal | Date: 18/06/2024 10:15:09 | Page 3 of 4\n"
        "TNREGINET Online Copy - Not for legal use\n"
        "\f"
        "SALE DEED - விற்பனைப் பத்திரம்\n"
        "Government of Tamil Nadu\n"
        "Sub-Registrar Office, Adyar, Chennai\n"
        "Document Number: CHN-ADY-2024-008742\n"
        "Page 4 of 4 | Doc Ref: APP-2024-9901\n"
        "Possession Details: Vacant physical possession handed over to the Buyer on 18/06/2024.\n"
        "Witness 1: Mr. Arun Prasad, R/o Thiruvanmiyur, Chennai\n"
        "Witness 2: Ms. Divya Natarajan, R/o Besant Nagar, Chennai\n"
        "Printed by Portal | Date: 18/06/2024 10:15:12 | Page 4 of 4\n"
        "TNREGINET Online Copy - Not for legal use\n"
        "End of document\n"
    )

    result = clean_ocr_text(multipage_deed)
    cleaned = result["cleaned_text"]
    stats = result["stats"]
    validation = result["validation"]

    assert stats["detected_pages"] == 4
    assert validation["passed"] is True, f"Validation failed: {validation}"
    assert validation["remaining_repeated_headers_footers"] == []
    assert validation["remaining_transaction_notes"] == []
    assert validation["remaining_page_numbers"] == []

    # Repeated deed title & doc number kept EXACTLY once (never duplicated across pages 2..4)
    # Pure repeated office chrome ("Sub-Registrar Office, Adyar, Chennai") removed completely
    assert cleaned.count("SALE DEED - விற்பனைப் பத்திரம்") == 1
    assert cleaned.count("Document Number: CHN-ADY-2024-008742") == 1
    assert cleaned.count("Sub-Registrar Office, Adyar, Chennai") == 0

    # Pure running headers, footers, print timestamps, page markers, and transaction blocks MUST be gone
    for unwanted in [
        "Government of Tamil Nadu",
        "Department of Registration",
        "Doc Ref: APP-2024-9901",
        "Printed by Portal",
        "TNREGINET Online Copy",
        "End of document",
        "Page 1 of 4",
        "Page 2 of 4",
        "Page 3 of 4",
        "Page 4 of 4",
        "பக்கம் 3 / 4",
        "--- 2 ---",
        "क म अ",
        "Payment Processing Details:",
        "Txn ID: TXN88299100",
        "Status: Completed",
        "₹5,000",
        "Transaction Note:",
    ]:
        assert unwanted not in cleaned, f"Unwanted noise survived cleaning: {unwanted}"

    # Every single meaningful Sale Deed legal detail MUST remain preserved
    for must_keep in [
        "Mr. Karthik Sundaram",
        "Mrs. Meenakshi Raman",
        "Registration Date: 18/06/2024",
        "₹85,00,000.00",
        "Late Shri Sundaram Iyer",
        "Plot No. 27, Bharathi Nagar, Sholinganallur, Chennai - 600119",
        "Survey Number: 342/2A",
        "Property Extent: 2,400 sq.ft.",
        "North: 30 feet Corporation Road",
        "South: Plot No. 28",
        "East: Plot No. 26",
        "West: Survey No. 342/1",
        "Possession Details: Vacant physical possession handed over to the Buyer on 18/06/2024.",
        "Witness 1: Mr. Arun Prasad",
        "Witness 2: Ms. Divya Natarajan",
    ]:
        assert must_keep in cleaned, f"Legal fact lost during cleaning: {must_keep}"


def test_removes_cost_rate_hindi_digits_and_extra_page_markers():
    raw = (
        "GIFT DEED - தானப் பத்திரம்\n"
        "Sub-Registrar Office, Anna Nagar, Chennai\n"
        "पृष्ठ १ / ४\n"
        "मुद्रांक शुल्क: 5000\n"
        "Cost: ₹5,000\n"
        "Per Page Rate: ₹10\n"
        "User Charges: ₹250\n"
        "₹5,000 paid towards portal fee\n"
        "Donor Name: Mr. Narayanan Venkat\n"
        "Donee Name: Ms. Lakshmi Narayanan\n"
        "Relationship: Father and Daughter\n"
        "Gift Details: Voluntary gift of residential land\n"
        "Document Number: CHN-ANN-2024-003219\n"
        "Registration Date: 09/07/2024\n"
        "2 | Page\n"
        "Sub-Registrar Office, Anna Nagar, Chennai\n"
        "Survey Number: 118/4B\n"
        "Property Extent: 1,800 sq.ft.\n"
        "Boundaries: North 24 ft Road\n"
        "Acceptance: Accepted voluntarily\n"
        "Ownership Transfer: Unconditional transfer\n"
        "Revocation Clause: Irrevocable\n"
        "Contd...\n"
    )
    result = clean_ocr_text(raw)
    cleaned = result["cleaned_text"]

    assert result["validation"]["passed"] is True
    for unwanted in [
        "Sub-Registrar Office, Anna Nagar, Chennai",
        "पृष्ठ १ / ४",
        "मुद्रांक शुल्क",
        "Cost: ₹5,000",
        "Per Page Rate:",
        "User Charges:",
        "paid towards portal fee",
        "2 | Page",
        "Contd...",
    ]:
        assert unwanted not in cleaned, f"Noise survived: {unwanted}"

    for must_keep in [
        "GIFT DEED - தானப் பத்திரம்",
        "Mr. Narayanan Venkat",
        "Ms. Lakshmi Narayanan",
        "Father and Daughter",
        "CHN-ANN-2024-003219",
        "09/07/2024",
        "118/4B",
        "1,800 sq.ft.",
        "Acceptance: Accepted voluntarily",
        "Ownership Transfer: Unconditional transfer",
        "Revocation Clause: Irrevocable",
    ]:
        assert must_keep in cleaned, f"Legal fact lost: {must_keep}"


def test_dataset_supports_editable_custom_json_tamil_english_and_ocr_spacing(tmp_path):
    import json

    custom_ds = {
        "version": "9.9.9-test",
        "languages": ["en", "ta"],
        "unwanted_header_footer_phrases": [
            "internal portal banner",
            "அலுவலக குறிப்பு மட்டும்",
        ],
        "unwanted_transcription_notes": [
            "ocr blur note",
        ],
        "unwanted_transaction_phrases": [
            "gateway fee note",
        ],
        "inline_removable_phrases": [
            "scan watermark",
        ],
        "repeated_office_header_phrases": [
            "sub-registrar office",
        ],
        "line_remove_patterns": [],
        "inline_remove_patterns": [],
        "protected_keywords": [
            "seller",
            "buyer",
            "sale amount",
            "document number",
            "விற்பனைப் பத்திரம்",
        ],
        "protected_amount_contexts": ["sale amount"],
    }
    ds_path = tmp_path / "custom_keywords.json"
    ds_path.write_text(json.dumps(custom_ds, ensure_ascii=False), encoding="utf-8")

    raw = (
        "INTERNAL    PORTAL-BANNER\n"  # Case-insensitive + OCR spacing variation
        "அலுவலக   குறிப்பு   மட்டும்\n"  # Tamil spacing variation
        "OCR   Blur   Note\n"
        "Gateway Fee Note: ₹5,000\n"
        "SALE DEED - விற்பனைப் பத்திரம் scan watermark\n"
        # Legal sentence containing an unwanted phrase MUST NOT be deleted as a whole!
        "Seller confirms Document Number 4455/2024 is valid despite earlier internal portal banner reference.\n"
        "Buyer: Mrs. Meenakshi Raman\n"
        "Sale Amount: ₹85,00,000.00\n"
    )
    result = clean_ocr_text(raw, dataset_path=ds_path)
    cleaned = result["cleaned_text"]
    stats = result["stats"]

    assert stats["dataset_version"] == "9.9.9-test"
    assert stats["removed_keywords_count"] >= 5
    assert stats["removed_lines_count"] >= 4
    assert stats["removed_dataset_lines"] >= 4

    # Standalone unwanted Tamil/English lines & inline watermark removed
    assert "INTERNAL    PORTAL-BANNER" not in cleaned
    assert "அலுவலக   குறிப்பு   மட்டும்" not in cleaned
    assert "OCR   Blur   Note" not in cleaned
    assert "Gateway Fee Note" not in cleaned
    assert "scan watermark" not in cleaned

    # Protected legal sentence containing the phrase is preserved verbatim!
    assert "Seller confirms Document Number 4455/2024 is valid" in cleaned
    assert "விற்பனைப் பத்திரம்" in cleaned
    assert "Mrs. Meenakshi Raman" in cleaned
    assert "Sale Amount: ₹85,00,000.00" in cleaned


def test_dataset_matches_tamil_transaction_and_header_phrases():
    raw = (
        "தமிழ்நாடு அரசு\n"
        "பதிவுத் துறை\n"
        "பரிவர்த்தனைக் குறிப்பு: ₹5,000\n"
        "சேவைக் கட்டணம்: ₹250\n"
        "ஸ்கேன் செய்யப்பட்ட நகல்\n"
        "SALE DEED - விற்பனைப் பத்திரம்\n"
        "ஆவண எண்: CHN-2024-1234\n"
        "விற்பனைத் தொகை: ₹45,00,000\n"
    )
    result = clean_ocr_text(raw)
    cleaned = result["cleaned_text"]

    assert "தமிழ்நாடு அரசு" not in cleaned
    assert "பதிவுத் துறை" not in cleaned
    assert "பரிவர்த்தனைக் குறிப்பு" not in cleaned
    assert "சேவைக் கட்டணம்" not in cleaned
    assert "ஸ்கேன் செய்யப்பட்ட நகல்" not in cleaned

    assert "விற்பனைப் பத்திரம்" in cleaned
    assert "ஆவண எண்: CHN-2024-1234" in cleaned
    assert "விற்பனைத் தொகை: ₹45,00,000" in cleaned
    assert result["stats"]["removed_keywords_count"] >= 5


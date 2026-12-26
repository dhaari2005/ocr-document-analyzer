/**
 * Realistic noisy OCR deed samples for testing Stage 1 (noise removal) and
 * Stage 2 (real AI model JSON dataset generation):
 *   1. Sale Deed (விற்பனைப் பத்திரம்)
 *   2. Gift Deed (தானப் பத்திரம்)
 *
 * Both include irrelevant Hindi letters/boilerplate, unwanted transaction notes,
 * standalone ₹5,000 fee noise, repeated headers/footers, page numbers, symbols,
 * and duplicate lines—while containing all meaningful legal fields.
 */

export const SAMPLE_SALE_DEED = `========================================================
भारतीय गैर न्यायिक
सत्यमेव जयते
INDIA NON-JUDICIAL E-STAMP
For Official Use Only
Sub-Registrar Office, Adyar, Chennai | Page 1 of 3
Scanned by CamScanner
Transaction Note: Online portal processing completed
₹5,000
--------------------------------------------------------

SALE DEED - விற்பனைப் பத்திரம் (विक्रय पत्र)
Document Number: CHN-ADY-2024-008742
Registration Date: 18/06/2024
क म अ
Sub-Registrar Office, Adyar, Chennai | Page 1 of 3

Seller Name: Mr. Karthik Sundaram, S/o Late Shri Sundaram Iyer, aged 52 years, residing at No. 14, 2nd Main Road, Adyar, Chennai - 600020.
Seller Name: Mr. Karthik Sundaram, S/o Late Shri Sundaram Iyer, aged 52 years, residing at No. 14, 2nd Main Road, Adyar, Chennai - 600020.

Buyer Name: Mrs. Meenakshi Raman, W/o Mr. Raman Krishnan, aged 38 years, residing at Flat 3B, Lakeview Apartments, Velachery, Chennai - 600042.

Sale Amount: ₹85,00,000.00 (Rupees Eighty Five Lakhs Only) | Convenience Fee: ₹5,000
Previous Owner: Late Shri Sundaram Iyer (acquired vide Document No. 2145/1998 dated 12/04/1998).
Current Owner: Mrs. Meenakshi Raman (transferee under this Sale Deed).

~~~~ ^ ¬ § ¶ ••••
--- 2 ---
Page 2 of 3
Sub-Registrar Office, Adyar, Chennai | Page 2 of 3
केवल कार्यालय प्रयोग हेतु
Transaction Remarks: Gateway settlement verified
₹5,000
Bank Charge: ₹5,000 (unrelated portal fee)
DRAFT DRAFT

Property Location: Plot No. 27, Bharathi Nagar, Sholinganallur, Chennai, Tamil Nadu - 600119
Survey Number: 342/2A
Property Extent: 2,400 sq.ft. (Two Thousand Four Hundred Square Feet)

Boundaries:
North: 30 feet wide Corporation Road
South: Plot No. 28 owned by Mr. Ramesh
East: Plot No. 26
West: Vacant Land in Survey No. 342/1

Possession Details: Vacant physical possession of the schedule property together with all original title deeds has been handed over to the Buyer on 18/06/2024.
Possession Details: Vacant physical possession of the schedule property together with all original title deeds has been handed over to the Buyer on 18/06/2024.

Sub-Registrar Office, Adyar, Chennai | Page 3 of 3
पृष्ठ संख्या 3 / 3
Printed on: 18/06/2024 04:15 PM
Website: https://tnreginet.example.gov.in
Computer generated copy, no signature required
Witness 1: Mr. Arun Prasad, R/o Thiruvanmiyur, Chennai
Witness 2: Ms. Divya Natarajan, R/o Besant Nagar, Chennai
छायाप्रति केवल संदर्भ हेतु
--------------------------------------------------------`;

export const SAMPLE_GIFT_DEED = `========================================================
भारतीय गैर न्यायिक
सत्यमेव जयते
INDIA NON-JUDICIAL E-STAMP
For Official Use Only
Sub-Registrar Office, Anna Nagar, Chennai | Page 1 of 3
Scanned by CamScanner
Transaction Note: Portal convenience charge recorded
₹5,000
--------------------------------------------------------

GIFT DEED - தானப் பத்திரம் (दान पत्र)
Document Number: CHN-ANN-2024-003219
Registration Date: 09/07/2024
अ य र

Donor Name: Mr. Narayanan Venkat, S/o Late Shri Venkataraman, aged 68 years, residing at No. 55, 6th Avenue, Anna Nagar, Chennai - 600040.
Donor Name: Mr. Narayanan Venkat, S/o Late Shri Venkataraman, aged 68 years, residing at No. 55, 6th Avenue, Anna Nagar, Chennai - 600040.

Donee Name: Ms. Lakshmi Narayanan, D/o Mr. Narayanan Venkat, aged 34 years, residing at No. 55, 6th Avenue, Anna Nagar, Chennai - 600040.
Relationship: Father and Daughter (Donor is the biological father of the Donee).

Gift Details: Out of natural love and affection, the Donor voluntarily gifts the residential land and building situated at Plot No. 12, West Extension, Anna Nagar, Chennai - 600101, free from all encumbrances and without any monetary consideration.

~~~~ ^ ¬ § ¶ ••••
--- 2 ---
Page 2 of 3
Sub-Registrar Office, Anna Nagar, Chennai | Page 2 of 3
केवल कार्यालय प्रयोग हेतु
Service Charge: ₹5,000
Transaction Status: Completed
DRAFT DRAFT

Survey Number: 118/4B
Property Extent: 1,800 sq.ft. (One Thousand Eight Hundred Square Feet)

Boundaries:
North: 24 feet Layout Road
South: House belonging to Mr. Vijayakumar
East: Plot No. 13
West: Plot No. 11

Acceptance: The Donee hereby voluntarily accepts the said gift of the schedule property and has taken peaceful possession thereof on 09/07/2024.
Ownership Transfer: With effect from the date of execution and registration, absolute right, title, interest, and ownership of the schedule property stand transferred unconditionally from the Donor to the Donee.
Revocation Clause: This Gift Deed is absolute and irrevocable; the Donor shall have no right to cancel or revoke this deed under any circumstances whatsoever.

Sub-Registrar Office, Anna Nagar, Chennai | Page 3 of 3
पृष्ठ संख्या 3 / 3
Printed on: 09/07/2024 11:40 AM
Website: https://tnreginet.example.gov.in
Computer generated copy, no signature required
Witness 1: Mr. Suresh Babu, R/o Kilpauk, Chennai
Witness 2: Mrs. Revathi Sekar, R/o Mogappair, Chennai
छायाप्रति केवल संदर्भ हेतु
--------------------------------------------------------`;

// Default alias
export const SAMPLE_OCR_DEED = SAMPLE_SALE_DEED;

from datetime import date, timedelta
from app.db import get_db_connection

SEED_DATA = [
    ("9847010001", "Kochi Coastal Builders", "ml", "Masonry & Tile Helper", 4, 1, "Edappally", "Ernakulam", "Kerala", "Edappally NH Bypass, Ernakulam, Kerala", 10.0261, 76.3125, 1, "08:00:00", 950, True, False),
    ("9847010002", "Kozhikode Agro Logistics", "ml", "Warehouse Loading", 3, 0, "Nadakkavu", "Kozhikode", "Kerala", "Nadakkavu Depot, Kozhikode, Kerala", 11.2740, 75.7804, 1, "07:30:00", 850, False, True),
    ("9847010003", "Trivandrum Heritage Paints", "ml", "Painting Helper", 2, 0, "Kazhakkoottam", "Thiruvananthapuram", "Kerala", "Kazhakkoottam Site, Thiruvananthapuram, Kerala", 8.5686, 76.8731, 2, "08:30:00", 900, True, True),
    ("9840020001", "Chennai Metro Civil Works", "en", "Construction Helper", 5, 2, "Guindy", "Chennai", "Tamil Nadu", "Guindy Industrial Estate, Chennai, Tamil Nadu", 13.0067, 80.2206, 1, "08:00:00", 900, True, False),
    ("9840020002", "Coimbatore Textile Supply", "en", "Cargo Loading", 3, 0, "Ganapathy", "Coimbatore", "Tamil Nadu", "Sathy Road Yard, Ganapathy, Coimbatore, Tamil Nadu", 11.0387, 76.9766, 1, "07:30:00", 800, False, True),
    ("9840020003", "Madurai Stone Craft", "en", "Stone Helper", 2, 0, "K Pudur", "Madurai", "Tamil Nadu", "K Pudur Works, Madurai, Tamil Nadu", 9.9482, 78.1502, 2, "08:00:00", 850, True, False),
    ("9848030001", "Hyderabad Deccan Infra", "te", "Construction", 4, 1, "Gachibowli", "Hyderabad", "Telangana", "Gachibowli Financial Zone, Hyderabad, Telangana", 17.4401, 78.3489, 1, "08:00:00", 920, True, False),
    ("9848030002", "Warangal Cold Chain", "te", "Loading", 3, 0, "Kazipet", "Hanamkonda", "Telangana", "Kazipet Market Yard, Hanamkonda, Telangana", 17.9689, 79.5290, 1, "07:00:00", 780, False, True),
    ("9848030003", "Khammam Highway Works", "te", "Site Helper", 3, 0, "Wyra Road", "Khammam", "Telangana", "Wyra Road Sector, Khammam, Telangana", 17.2473, 80.1514, 2, "07:30:00", 750, True, False),
    ("9849040001", "Vizag Port Cargo Services", "te", "Loading", 4, 1, "Gajuwaka", "Visakhapatnam", "Andhra Pradesh", "Gajuwaka Industrial Belt, Visakhapatnam, Andhra Pradesh", 17.6868, 83.2185, 1, "07:30:00", 880, True, True),
    ("9849040002", "Vijayawada Riverfront Builders", "te", "Mason Helper", 3, 0, "Auto Nagar", "Krishna", "Andhra Pradesh", "Auto Nagar Phase 2, Vijayawada, Andhra Pradesh", 16.4937, 80.6686, 1, "08:00:00", 850, False, False),
    ("9849040003", "Tirupati Civic Care", "te", "Maintenance Helper", 2, 0, "Renigunta Road", "Tirupati", "Andhra Pradesh", "Renigunta Road Zone, Tirupati, Andhra Pradesh", 13.6288, 79.4192, 2, "07:00:00", 760, True, False),
    ("9845050001", "Bengaluru Whitefield Structures", "en", "Construction Helper", 5, 2, "Whitefield", "Bengaluru Urban", "Karnataka", "ITPL Main Rd, Whitefield, Bengaluru, Karnataka", 12.9698, 77.7500, 1, "08:00:00", 960, True, False),
    ("9845050002", "Mysuru Silk & Goods Depot", "en", "Loading Helper", 3, 0, "Hootagalli", "Mysuru", "Karnataka", "Hootagalli Industrial Area, Mysuru, Karnataka", 12.3406, 76.5973, 1, "08:00:00", 820, False, True),
    ("9845050003", "Mangaluru Coastal Yard", "en", "Utility Helper", 2, 0, "Surathkal", "Dakshina Kannada", "Karnataka", "Surathkal Port Link, Mangaluru, Karnataka", 13.0114, 74.7943, 2, "07:30:00", 870, True, False),
]


def seed() -> None:
    today = date.today()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            for row in SEED_DATA:
                (
                    phone, name, lang, work_type, seats_total, seats_filled,
                    area, district, state, location_text, lat, lng,
                    day_offset, start_time, wage_per_day, food_provided, transport_provided
                ) = row
                cur.execute(
                    """
                    INSERT INTO users (phone, role, name, language, area, district, state, lat, lng)
                    VALUES (%s, 'owner', %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (phone) DO UPDATE SET
                        name = EXCLUDED.name,
                        language = EXCLUDED.language,
                        area = EXCLUDED.area,
                        district = EXCLUDED.district,
                        state = EXCLUDED.state,
                        lat = EXCLUDED.lat,
                        lng = EXCLUDED.lng
                    RETURNING id
                    """,
                    (phone, name, lang, area, district, state, lat, lng),
                )
                owner_id = cur.fetchone()["id"]
                work_dt = (today + timedelta(days=day_offset)).isoformat()
                cur.execute(
                    "SELECT id FROM jobs WHERE owner_id = %s AND work_type = %s AND area = %s AND work_date = %s::date",
                    (owner_id, work_type, area, work_dt),
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        INSERT INTO jobs (
                            owner_id, work_type, seats_total, seats_filled,
                            area, district, state, location_text,
                            lat, lng, work_date, start_time, wage_per_day,
                            food_provided, transport_provided, status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::date, %s::time, %s, %s, %s, 'open')
                        """,
                        (
                            owner_id, work_type, seats_total, seats_filled,
                            area, district, state, location_text,
                            lat, lng, work_dt, start_time, wage_per_day,
                            food_provided, transport_provided,
                        ),
                    )
    print(f"Seeded {len(SEED_DATA)} South Indian jobs.")


if __name__ == "__main__":
    seed()

from sqlalchemy import text
from database import engine


with engine.connect() as connection:

    result = connection.execute(
        text("SELECT CURRENT_DATABASE()")
    )

    print("Connected to:", result.scalar())
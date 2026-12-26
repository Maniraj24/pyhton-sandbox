from sqlalchemy import create_engine

engine = create_engine("postgresql+psycopg:///products_db")

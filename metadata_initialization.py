from sqlmodel import create_engine,SQLModel
engine = create_engine("sqlite:///./meta.db")
SQLModel.metadata.create_all(engine)
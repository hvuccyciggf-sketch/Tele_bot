from sqlalchemy import create_engine, Column, Integer, String, ForeignKey, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship

DATABASE_URL = "sqlite:///./lectures.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(Integer, unique=True, index=True)
    username = Column(String, nullable=True)
    full_name = Column(String, nullable=True)
    is_admin = Column(Boolean, default=False)
    is_owner = Column(Boolean, default=False)
    role = Column(String, default="user")
    
    # Explicitly adding permission columns
    can_add_subject = Column(Boolean, default=False)
    can_del_subject = Column(Boolean, default=False)
    can_add_lecture = Column(Boolean, default=False)
    can_del_lecture = Column(Boolean, default=False)
    can_broadcast = Column(Boolean, default=False)

    favorites = relationship("Favorite", back_populates="user")

class Year(Base):
    __tablename__ = "years"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    subjects = relationship("Subject", back_populates="year")

class Subject(Base):
    __tablename__ = "subjects"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    year_id = Column(Integer, ForeignKey("years.id"))
    year = relationship("Year", back_populates="subjects")
    lectures = relationship("Lecture", back_populates="subject")

class Lecture(Base):
    __tablename__ = "lectures"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    file_id = Column(String)
    subject_id = Column(Integer, ForeignKey("subjects.id"))
    downloads_count = Column(Integer, default=0)
    subject = relationship("Subject", back_populates="lectures")
    favorites = relationship("Favorite", back_populates="lecture")

class Favorite(Base):
    __tablename__ = "favorites"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    lecture_id = Column(Integer, ForeignKey("lectures.id"))
    user = relationship("User", back_populates="favorites")
    lecture = relationship("Lecture", back_populates="favorites")

def create_db_and_tables():
    Base.metadata.create_all(engine)

if __name__ == "__main__":
    create_db_and_tables()

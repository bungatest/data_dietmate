from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

LABEL_COLUMNS: tuple[str, ...] = (
    "cocok_sarapan",
    "cocok_siang",
    "cocok_malam",
    "alergen_kacang",
    "alergen_kerang_udang",
    "alergen_susu",
    "alergen_gluten",
    "alergen_telur",
    "vegetarian",
    "pedas",
)

class Recipe(Base):
    # Tabel Recipe
    __tablename__ = "recipes"

    recipe_id: Mapped[str] = mapped_column(String(50), primary_key=True, index=True)
    nama_masakan: Mapped[str] = mapped_column(String(255), nullable=False)
    kategori: Mapped[str | None] = mapped_column(String(100), nullable=True)
    jumlah_porsi: Mapped[int] = mapped_column(Integer, default=1)
    basis_porsi: Mapped[str] = mapped_column(String(50), default="1 porsi")
    kalori_kkal: Mapped[float | None] = mapped_column(Float, default=0.0)
    protein_g: Mapped[float | None] = mapped_column(Float, default=0.0)
    karbohidrat_g: Mapped[float | None] = mapped_column(Float, default=0.0)
    lemak_g: Mapped[float | None] = mapped_column(Float, default=0.0)
    bahan_bahan: Mapped[str | None] = mapped_column(Text, nullable=True)
    cara_memasak: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    jenis: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cocok_sarapan: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cocok_siang: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cocok_malam: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    alergen_kacang: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    alergen_kerang_udang: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    alergen_susu: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    alergen_gluten: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    alergen_telur: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    vegetarian: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pedas: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    waktu_masak_menit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ringkasan: Mapped[str | None] = mapped_column(Text, nullable=True)
    sumber_label: Mapped[str | None] = mapped_column(String(20), nullable=True)


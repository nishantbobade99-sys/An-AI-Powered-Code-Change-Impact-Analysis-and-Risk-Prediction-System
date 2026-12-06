class Base:
    pass

class Order(Base):
    __tablename__ = 'orders'
    id: int = 1

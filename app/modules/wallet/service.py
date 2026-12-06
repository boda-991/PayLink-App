from app.modules.user.repository import UserRepository


class UserService:

    instance = None

    def init(self):
        self.repository = UserRepository.get_instance()

    @classmethod
    def get_instance(cls):
        if cls.instance is None:
            cls.instance = cls()

        return cls.instance

    # Business logic will be added later
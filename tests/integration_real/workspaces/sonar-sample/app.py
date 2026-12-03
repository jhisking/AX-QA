"""SonarQube 분석 대상 예제 코드(의도적으로 중복·간단한 코드 냄새 포함)."""


def add(a, b):
    return a + b


def risky(password=""):
    query = "SELECT * FROM users WHERE pw = '" + password + "'"
    return query


def unused(x):
    if x == x:
        return True
    return False

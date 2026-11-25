-- Execute as a MySQL administrator; replace the example password locally.
CREATE DATABASE IF NOT EXISTS pulselens CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER IF NOT EXISTS 'pulselens'@'localhost' IDENTIFIED BY 'CHANGE_ME';
GRANT ALL PRIVILEGES ON pulselens.* TO 'pulselens'@'localhost';
-- Set DATABASE_URL=mysql+pymysql://pulselens:<url-encoded-password>@localhost:3306/pulselens?charset=utf8mb4
-- SQLAlchemy creates tables at startup. SQLite and MySQL hold separate datasets.

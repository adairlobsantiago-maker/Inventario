{-# LANGUAGE OverloadedStrings #-}

import Control.Exception (SomeException, bracket, try)
import qualified Data.ByteString as BS
import Data.Char (isSpace)
import Data.List (intercalate)
import Database.SQLite.Simple
import System.Directory (doesFileExist)
import System.Environment (getArgs)
import Text.Read (readMaybe)

trim :: String -> String
trim = f . f
  where
    f = reverse . dropWhile isSpace

escapeJson :: String -> String
escapeJson = concatMap escapar
  where
    escapar '"' = "\\\""
    escapar '\\' = "\\\\"
    escapar '\n' = "\\n"
    escapar '\r' = "\\r"
    escapar '\t' = "\\t"
    escapar c = [c]

jsonError :: String -> String
jsonError msg = "{\"ok\":false,\"error\":\"" ++ escapeJson msg ++ "\"}"

itemToJson :: (Int, String, Int) -> String
itemToJson (i, n, c) =
  "{\"id\":"
    ++ show i
    ++ ",\"nombre\":\""
    ++ escapeJson n
    ++ "\""
    ++ ",\"cantidad\":"
    ++ show c
    ++ "}"

withDB :: String -> (Connection -> IO a) -> IO (Either String a)
withDB dbPath action = do
  res <- try $ bracket (open dbPath) close $ \conn -> do
    execute_
      conn
      "CREATE TABLE IF NOT EXISTS inventario (\
      \id INTEGER PRIMARY KEY AUTOINCREMENT, \
      \nombre TEXT NOT NULL, \
      \cantidad INTEGER NOT NULL, \
      \imagen_blob BLOB)"
    action conn
  case res of
    Left (ex :: SomeException) -> pure (Left (show ex))
    Right val -> pure (Right val)

insertarItem :: String -> String -> Int -> SQLData -> IO ()
insertarItem dbPath nombre cantidad imgData = do
  dbRes <- withDB dbPath $ \conn -> do
    execute
      conn
      "INSERT INTO inventario (nombre, cantidad, imagen_blob) VALUES (?, ?, ?)"
      (nombre, cantidad, imgData)
    [Only lastId] <- query_ conn "SELECT last_insert_rowid()" :: IO [Only Int]
    pure (lastId :: Int)
  case dbRes of
    Left err -> putStrLn (jsonError err)
    Right newId -> putStrLn ("{\"ok\":true,\"id\":" ++ show newId ++ "}")

main :: IO ()
main = do
  args <- getArgs
  let dbPath = "app.db"
  case args of
    ["add", rawNombre, cantStr] -> do
      let nombre = trim rawNombre
      case (null nombre, readMaybe cantStr :: Maybe Int) of
        (True, _) -> putStrLn (jsonError "El nombre no puede estar vacio.")
        (_, Nothing) -> putStrLn (jsonError "La cantidad debe ser un numero entero.")
        (_, Just c) | c < 0 -> putStrLn (jsonError "La cantidad debe ser mayor o igual a 0.")
        (_, Just cantidad) -> insertarItem dbPath nombre cantidad SQLNull

    ["add", rawNombre, cantStr, rutaImg] -> do
      let nombre = trim rawNombre
      case (null nombre, readMaybe cantStr :: Maybe Int) of
        (True, _) -> putStrLn (jsonError "El nombre no puede estar vacio.")
        (_, Nothing) -> putStrLn (jsonError "La cantidad debe ser un numero entero.")
        (_, Just c) | c < 0 -> putStrLn (jsonError "La cantidad debe ser mayor o igual a 0.")
        (_, Just cantidad) ->
          if null (trim rutaImg)
            then insertarItem dbPath nombre cantidad SQLNull
            else do
              existe <- doesFileExist rutaImg
              if not existe
                then putStrLn (jsonError ("No existe la imagen: " ++ rutaImg))
                else do
                  bytesRes <- try (BS.readFile rutaImg) :: IO (Either SomeException BS.ByteString)
                  case bytesRes of
                    Left ex -> putStrLn (jsonError ("Error leyendo imagen: " ++ show ex))
                    Right imgBytes -> insertarItem dbPath nombre cantidad (SQLBlob imgBytes)

    ["list"] -> do
      dbRes <- withDB dbPath $ \conn ->
        query_ conn "SELECT id, nombre, cantidad FROM inventario ORDER BY id ASC"
          :: IO [(Int, String, Int)]
      case dbRes of
        Left err -> putStrLn (jsonError err)
        Right rows -> do
          let cuerpo = intercalate "," (map itemToJson rows)
          putStrLn ("[" ++ cuerpo ++ "]")

    ["img", idStr, rutaSalida] ->
      case readMaybe idStr :: Maybe Int of
        Nothing -> putStrLn (jsonError "ID invalido.")
        Just targetId -> do
          dbRes <- withDB dbPath $ \conn ->
            query conn "SELECT imagen_blob FROM inventario WHERE id = ?" (Only targetId)
              :: IO [Only (Maybe SQLData)]
          case dbRes of
            Left err -> putStrLn (jsonError err)
            Right [Only (Just (SQLBlob blobBytes))] -> do
              writeRes <- try (BS.writeFile rutaSalida blobBytes) :: IO (Either SomeException ())
              case writeRes of
                Left ex -> putStrLn (jsonError ("Error escribiendo cache: " ++ show ex))
                Right () ->
                  putStrLn ("{\"ok\":true,\"ruta\":\"" ++ escapeJson rutaSalida ++ "\"}")
            Right _ -> putStrLn (jsonError "Imagen no encontrada para el ID indicado.")

    ["set_img", idStr, rutaImg] ->
      case readMaybe idStr :: Maybe Int of
        Nothing -> putStrLn (jsonError "ID invalido.")
        Just targetId -> do
          existe <- doesFileExist rutaImg
          if not existe
            then putStrLn (jsonError ("No existe la imagen: " ++ rutaImg))
            else do
              bytesRes <- try (BS.readFile rutaImg) :: IO (Either SomeException BS.ByteString)
              case bytesRes of
                Left ex -> putStrLn (jsonError ("Error leyendo imagen: " ++ show ex))
                Right imgBytes -> do
                  dbRes <- withDB dbPath $ \conn -> do
                    execute
                      conn
                      "UPDATE inventario SET imagen_blob = ? WHERE id = ?"
                      (SQLBlob imgBytes, targetId)
                    changes conn
                  case dbRes of
                    Left err -> putStrLn (jsonError err)
                    Right nCambios | nCambios > 0 ->
                      putStrLn ("{\"ok\":true,\"id\":" ++ show targetId ++ "}")
                    Right _ -> putStrLn (jsonError "No se encontro el elemento para actualizar imagen.")

    ["clear_img", idStr] ->
      case readMaybe idStr :: Maybe Int of
        Nothing -> putStrLn (jsonError "ID invalido.")
        Just targetId -> do
          dbRes <- withDB dbPath $ \conn -> do
            execute
              conn
              "UPDATE inventario SET imagen_blob = NULL WHERE id = ?"
              (Only targetId)
            changes conn
          case dbRes of
            Left err -> putStrLn (jsonError err)
            Right nCambios | nCambios > 0 ->
              putStrLn ("{\"ok\":true,\"id\":" ++ show targetId ++ "}")
            Right _ -> putStrLn (jsonError "No se encontro el elemento para limpiar imagen.")

    ["update", idStr, rawNombre, cantStr] -> do
      let nombre = trim rawNombre
      case (readMaybe idStr :: Maybe Int, null nombre, readMaybe cantStr :: Maybe Int) of
        (Nothing, _, _) -> putStrLn (jsonError "ID invalido.")
        (_, True, _) -> putStrLn (jsonError "El nombre no puede estar vacio.")
        (_, _, Nothing) -> putStrLn (jsonError "La cantidad debe ser un numero entero.")
        (_, _, Just c) | c < 0 -> putStrLn (jsonError "La cantidad debe ser mayor o igual a 0.")
        (Just targetId, False, Just cantidad) -> do
          dbRes <- withDB dbPath $ \conn -> do
            execute
              conn
              "UPDATE inventario SET nombre = ?, cantidad = ? WHERE id = ?"
              (nombre, cantidad, targetId)
            changes conn
          case dbRes of
            Left err -> putStrLn (jsonError err)
            Right nCambios | nCambios > 0 ->
              putStrLn ("{\"ok\":true,\"id\":" ++ show targetId ++ "}")
            Right _ -> putStrLn (jsonError "No se encontro el elemento a actualizar.")

    ["delete", idStr] ->
      case readMaybe idStr :: Maybe Int of
        Nothing -> putStrLn (jsonError "ID invalido.")
        Just targetId -> do
          dbRes <- withDB dbPath $ \conn -> do
            execute conn "DELETE FROM inventario WHERE id = ?" (Only targetId)
            changes conn
          case dbRes of
            Left err -> putStrLn (jsonError err)
            Right nCambios | nCambios > 0 ->
              putStrLn ("{\"ok\":true,\"id\":" ++ show targetId ++ "}")
            Right _ -> putStrLn (jsonError "No se encontro el elemento a eliminar.")

    _ ->
      putStrLn
        (jsonError "Uso: main add <nombre> <cantidad> [<img_path>] | list | img <id> <out_path> | set_img <id> <img_path> | clear_img <id> | update <id> <nombre> <cantidad> | delete <id>")
:- dynamic item/3.
:- discontiguous item/3.

sin_stock(Id, Nombre) :-
    item(Id, Nombre, 0).

stock_bajo(Id, Nombre, Cantidad) :-
    item(Id, Nombre, Cantidad),
    Cantidad > 0,
    Cantidad < 10.

alerta_stock(Id, Nombre, Cantidad, agotado) :-
    sin_stock(Id, Nombre),
    Cantidad = 0.

alerta_stock(Id, Nombre, Cantidad, bajo) :-
    stock_bajo(Id, Nombre, Cantidad).
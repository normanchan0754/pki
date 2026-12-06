from django.conf import settings
from django.db import connections, ConnectionHandler, ConnectionProxy
from django.http import JsonResponse
from django.shortcuts import render
from datetime import datetime

from .models import Basedata


def hanginglines(request):
    return render(request, 'sunrise\\hanginglines.html')


def hanginglines_api(request):
    factory = request.GET.get('factory', '').strip()
    workline = request.GET.get('workline', '').strip()
    station = request.GET.get('station', '').strip()
    date_text = request.GET.get('date', '').strip() or date.today().isoformat()
    if not factory or not workline:
        return JsonResponse({'factory': factory, 'data': [], 'error': 'factory and workline are required', },
            status=400)

    if not workline.replace('_', '').isalnum():
        return JsonResponse({'factory': factory, 'data': [], 'error': 'invalid workline', }, status=400)

    if station and not station.isdigit():
        return JsonResponse({'factory': factory, 'data': [], 'error': 'invalid station', }, status=400)

    try:
        datetime.strptime(date_text, '%Y-%m-%d')
    except ValueError:
        return JsonResponse({'factory': factory, 'workline': workline, 'station': station, 'date': date, 'data': [],
            'error': 'invalid date, use YYYY-MM-DD', }, status=400)
    config = (
        Basedata.objects
        .filter(myname=factory)
        .values_list('mydesc', flat=True)
        .first()
    )

    if not config:
        return JsonResponse({
            'factory': factory,
            'data': [],
            'error': f'Factory config not found: {factory}',
        }, status=500)

    try:
        host, user, password, database, *_ = config.split(',')

        para = {
            'default': {
                'ENGINE': 'mssql',
                'NAME': database,
                'USER': user,
                'PASSWORD': password,
                'HOST': host,
                'PORT': '',
                'OPTIONS': {
                    'driver': 'ODBC Driver 18 for SQL Server',
                    'extra_params': 'TrustServerCertificate=yes;Encrypt=no;',
                },
            }
        }

        connections = ConnectionHandler(para)
        connection = ConnectionProxy(connections, 'default')

        cursor = connection.cursor()

        sql = f"""
        WITH x AS (
            SELECT
                h.ProcessTime,
                s.StationID,
                l.WorkLine,
                h.SeqNo
            FROM dbo.tRackHis h
            LEFT JOIN dbo.tStation s
                ON h.Station_guid = s.guid
            LEFT JOIN dbo.tLine l
                ON s.Line_guid = l.guid
            WHERE h.ProcessTime >= '{date_text} 00:00:00'
              AND h.ProcessTime < DATEADD(DAY, 1, '{date_text} 00:00:00')
              AND l.WorkLine = '{workline}'
        """

        if station:
            sql += f"""
              AND s.StationID = {int(station)}
            """

        sql += """
        )
        SELECT
            x.ProcessTime,
            x.StationID,
            x.WorkLine,
            x.SeqNo,
            p.PrevProcessTime,
            DATEDIFF(
                MILLISECOND,
                p.PrevProcessTime,
                x.ProcessTime
            ) / 1000.0 AS IntervalSec
        FROM x
        OUTER APPLY (
            SELECT TOP 1
                x2.ProcessTime AS PrevProcessTime
            FROM x x2
            WHERE x2.WorkLine = x.WorkLine
              AND x2.StationID = x.StationID
              AND x2.ProcessTime < x.ProcessTime
            ORDER BY x2.ProcessTime DESC
        ) p
        WHERE p.PrevProcessTime IS NOT NULL
        ORDER BY x.ProcessTime DESC
        """

        cursor.execute(sql)

        # cursor.execute(sql, params)

        columns = [
            desc[0]
            for desc in cursor.description
        ]

        rows = [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]

        data = []

        for row in rows:
            data.append({
                'ProcessTime': (
                    row['ProcessTime'].isoformat()
                    if row['ProcessTime']
                    else None
                ),
                'StationID': row['StationID'],
                'WorkLine': row['WorkLine'],
                'SeqNo': row['SeqNo'],
                'PrevProcessTime': (
                    row['PrevProcessTime'].isoformat()
                    if row['PrevProcessTime']
                    else None
                ),
                'IntervalSec': (
                    float(row['IntervalSec'])
                    if row['IntervalSec'] is not None
                    else None
                ),
            })

        return JsonResponse({
            'factory': factory,
            'data': data,
            'count': len(data),
        })

    except Exception as e:
        return JsonResponse({
            'factory': factory,
            'data': [],
            'error': str(e),
        }, status=500)

    finally:
        try:
            connection.close()
        except Exception:
            pass
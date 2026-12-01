
import pytz
import datetime as dt


def eventCreator(eventName, eventType, year, month, day, startTime, endTime):
    # last index of array for type of event
    eventTemplate = {
        'summary': f'{eventName} - {eventType}',
        'colorId': '6',
        'start': {
            'dateTime': 'tmp',
            'timeZone': 'Australia/Victoria'
        },
        'end':{
            'dateTime': 'tmp',
            'timeZone': 'Australia/Victoria'
        },
        'reminders':{
            'useDefault': True,
        }
    }

    # there was no year in the input string
    if year == None:
        year = str(dt.datetime.today().year)

    localTimeZone = pytz.timezone('Australia/Melbourne')
    curDate = dt.datetime(int(year),int(month),int(day))
    daylightSavingCheck = bool(localTimeZone.localize(curDate).dst())
    timezoneVal = ''
    if daylightSavingCheck:
        timezoneVal = 11
    else:
        timezoneVal = 10

    startTimeFormat = str(year)+'-'+str(month)+'-'+str(day)+'T'+startTime+':00+{}:00'.format(timezoneVal)
    endTimeFormat = str(year)+'-'+str(month)+'-'+str(day)+'T'+endTime+':00+{}:00'.format(timezoneVal)
    eventTemplate['start']['dateTime'] = startTimeFormat
    eventTemplate['end']['dateTime'] = endTimeFormat
    
    if eventType == 'Performance' or eventType == 'Concert':
        eventTemplate['colorId'] = '6'
    elif eventType == 'Sitzprobe' or eventType == 'Dress Rehearsal':
        eventTemplate['colorId'] = '5'
    else:
        eventTemplate.pop('colorId', None)

    return eventTemplate
